# evals/cli.py
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import click
import yaml
from rich.console import Console

from evals.runner import EvalRunner
from evals.optimizer import PromptOptimizer
from evals.schema import (
    TestCase, ScoringRubric, ScoreType, Split,
    FeedbackEntry, FeedbackRating,
)

console = Console()


def _load_cases(cases_path: str) -> list[TestCase]:
    data = yaml.safe_load(Path(cases_path).read_text())
    cases = []
    for item in data["cases"]:
        rubric = ScoringRubric(
            scorer_type=ScoreType(item["rubric"]["scorer_type"]),
            judge_model=item["rubric"].get("judge_model"),
            json_schema=item["rubric"].get("json_schema"),
            dimensions=item["rubric"].get("dimensions", []),
        )
        cases.append(TestCase(
            id=item["id"],
            input_template=item["input_template"],
            variables=item.get("variables", {}),
            expected_output=item.get("expected_output"),
            rubric=rubric,
            split=Split(item.get("split", "train")),
            tags=item.get("tags", []),
        ))
    return cases


def _make_runner(runner_type: str, model: str):
    if runner_type == "anthropic":
        from evals.runners.anthropic import AnthropicRunner
        return AnthropicRunner(model=model)
    elif runner_type == "ollama":
        from evals.runners.ollama import OllamaRunner
        return OllamaRunner(model=model)
    else:
        raise ValueError(f"Unknown runner type: {runner_type}. Use 'anthropic' or 'ollama'.")


@click.group()
@click.option("--db", default="results.db", help="Path to SQLite results DB")
@click.pass_context
def cli(ctx, db):
    ctx.ensure_object(dict)
    ctx.obj["db"] = db


@cli.command()
@click.option("--run-id", required=True)
@click.option("--case-id", required=True)
@click.option("--rating", required=True, type=click.Choice(["thumbs_up", "thumbs_down"]))
@click.option("--notes", default=None)
@click.pass_context
def feedback(ctx, run_id, case_id, rating, notes):
    """Record user feedback on a run output."""
    from evals.store import ResultsStore
    store = ResultsStore(Path(ctx.obj["db"]))
    entry = FeedbackEntry(
        run_id=run_id,
        case_id=case_id,
        rating=FeedbackRating(rating),
        created_at=datetime.now(timezone.utc).isoformat(),
        notes=notes,
    )
    store.save_feedback(entry)
    console.print(f"[green]Feedback saved[/green]: {run_id}/{case_id} -> {rating}")


@cli.command()
@click.option("--prompt", required=True, help="Initial system prompt text")
@click.option("--cases", required=True, help="Path to YAML cases file")
@click.option("--model", required=True, help="Model identifier to test")
@click.option("--runner-type", default="anthropic", type=click.Choice(["anthropic", "ollama"]))
@click.option("--optimizer-model", default="claude-sonnet-4-6")
@click.option("--max-iterations", default=5, show_default=True)
@click.option("--improvement-threshold", default=0.02, show_default=True)
@click.option("--registry", default="prompts/", help="Prompt registry directory")
@click.option("--budget", default=None, type=float, help="Max USD spend before aborting")
@click.option("--no-interactive", is_flag=True, default=False, help="Skip human approval prompts (CI mode)")
@click.pass_context
def loop(ctx, prompt, cases, model, runner_type, optimizer_model, max_iterations,
         improvement_threshold, registry, budget, no_interactive):
    """Run the self-learning optimization loop."""
    db_path = Path(ctx.obj["db"])
    eval_runner = EvalRunner(store_path=db_path, registry_path=Path(registry))
    optimizer = PromptOptimizer(optimizer_model=optimizer_model)
    model_runner = _make_runner(runner_type, model)

    test_cases = _load_cases(cases)
    train_cases = [c for c in test_cases if c.split == Split.TRAIN]
    holdout_cases = [c for c in test_cases if c.split == Split.HOLDOUT]

    current_version = eval_runner.registry.save(prompt)
    total_spent = 0.0
    prev_avg_score: Optional[float] = None
    dry_streak = 0

    console.print(f"[bold]Optimization loop[/bold] -- model: {model}, max_iterations: {max_iterations}")

    for iteration in range(1, max_iterations + 1):
        if budget and total_spent >= budget:
            console.print(f"[yellow]Budget cap ${budget:.2f} reached. Stopping.[/yellow]")
            break

        console.print(f"\n[bold]Iteration {iteration}/{max_iterations}[/bold] -- prompt: {current_version.hash}")
        est = eval_runner.estimate_cost(train_cases, model_runner)
        console.print(f"  Estimated cost: ${est:.4f}")

        run_id, cost = eval_runner.run(
            cases=train_cases, runner=model_runner, prompt_version=current_version
        )
        total_spent += cost
        console.print(f"  Run {run_id} -- cost: ${cost:.4f} | total: ${total_spent:.4f}")

        scores = eval_runner.store.get_scores(run_id)
        avg_score = sum(s.value for s in scores) / len(scores) if scores else 0.0
        console.print(f"  Avg score: {avg_score:.3f}")

        if prev_avg_score is not None:
            delta = avg_score - prev_avg_score
            if delta < improvement_threshold:
                dry_streak += 1
                console.print(f"  [yellow]No improvement ({delta:+.3f}). Dry streak: {dry_streak}/2[/yellow]")
                if dry_streak >= 2:
                    console.print("[yellow]Plateau detected. Stopping.[/yellow]")
                    break
            else:
                dry_streak = 0
        prev_avg_score = avg_score

        outputs = eval_runner.store.get_outputs(run_id)
        worst = optimizer._select_worst_cases(outputs, scores, n=5)
        feedback_entries = eval_runner.store.get_feedback(run_id)
        feedback_signal = optimizer._feedback_signal(feedback_entries) if feedback_entries else None

        if not worst and feedback_signal is None:
            console.print("[yellow]No signal for optimizer. Stopping.[/yellow]")
            break

        new_prompt_text = optimizer.propose(
            current_prompt=current_version.system_prompt,
            worst_cases=worst,
            feedback_signal=feedback_signal,
        )
        console.print(f"\n  Proposed: {new_prompt_text[:120]}{'...' if len(new_prompt_text) > 120 else ''}")

        if no_interactive:
            console.print("  [yellow]CI mode: skipping promotion.[/yellow]")
            continue

        approve = click.confirm("\n  Promote this prompt?", default=False)
        if not approve:
            console.print("  [yellow]Skipped.[/yellow]")
            continue

        current_version = eval_runner.registry.save(
            new_prompt_text,
            parent_hash=current_version.hash,
            optimizer_notes=f"Iteration {iteration}, avg_score={avg_score:.3f}",
        )
        console.print(f"  [green]Promoted -> {current_version.hash}[/green]")

    if holdout_cases:
        console.print("\n[bold]Holdout evaluation...[/bold]")
        holdout_run_id, holdout_cost = eval_runner.run(
            cases=holdout_cases, runner=model_runner,
            prompt_version=current_version, allow_holdout=True
        )
        total_spent += holdout_cost
        holdout_scores = eval_runner.store.get_scores(holdout_run_id)
        holdout_avg = sum(s.value for s in holdout_scores) / len(holdout_scores) if holdout_scores else 0.0
        console.print(f"  Holdout avg: {holdout_avg:.3f} | cost: ${holdout_cost:.4f}")

    console.print(f"\n[bold green]Done.[/bold green] Total spend: ${total_spent:.4f}")
    console.print(f"Final prompt hash: {current_version.hash}")


@cli.command("detect-drift")
@click.option("--prompt-hash", required=True)
@click.option("--cases", required=True)
@click.option("--model", required=True)
@click.option("--runner-type", default="anthropic", type=click.Choice(["anthropic", "ollama"]))
@click.option("--registry", default="prompts/")
@click.pass_context
def detect_drift(ctx, prompt_hash, cases, model, runner_type, registry):
    """Re-run a prompt hash and compare scores to previous runs."""
    db_path = Path(ctx.obj["db"])
    eval_runner = EvalRunner(store_path=db_path, registry_path=Path(registry))
    model_runner = _make_runner(runner_type, model)
    test_cases = _load_cases(cases)
    version = eval_runner.registry.load(prompt_hash)

    run_id, cost = eval_runner.run(cases=test_cases, runner=model_runner, prompt_version=version)
    new_scores = eval_runner.store.get_scores(run_id)
    new_avg = sum(s.value for s in new_scores) / len(new_scores) if new_scores else 0.0

    prev_scores = eval_runner.store.get_scores_for_prompt(prompt_hash)
    prev_values = [s.value for s in prev_scores if s.run_id != run_id]
    if prev_values:
        prev_avg = sum(prev_values) / len(prev_values)
        delta = new_avg - prev_avg
        if abs(delta) >= 0.05:
            console.print(f"[bold yellow]Drift detected![/bold yellow] D={delta:+.3f} (prev={prev_avg:.3f} -> now={new_avg:.3f})")
        else:
            console.print(f"[green]No significant drift.[/green] D={delta:+.3f}")
    else:
        console.print(f"No prior runs for {prompt_hash}. Baseline set: {new_avg:.3f}")
