# evals/cli.py
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import click
import yaml
from rich.console import Console
from rich.table import Table

from evals.optimizer import PromptOptimizer
from evals.runner import EvalRunner
from evals.schema import (
    FeedbackEntry, FeedbackRating, ScoreType, ScoringRubric, Split, TestCase,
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


def _make_runner(runner_type: str, model: str, max_tokens: int = 2048):
    if runner_type == "anthropic":
        from evals.runners.anthropic import AnthropicRunner
        return AnthropicRunner(model=model, max_tokens=max_tokens)
    elif runner_type == "ollama":
        from evals.runners.ollama import OllamaRunner
        return OllamaRunner(model=model, max_tokens=max_tokens)
    else:
        raise ValueError(f"Unknown runner type: {runner_type}. Use 'anthropic' or 'ollama'.")


def _resolve_prompt(eval_runner: EvalRunner, prompt: Optional[str],
                    prompt_file: Optional[str], prompt_hash: Optional[str]):
    given = [x for x in (prompt, prompt_file, prompt_hash) if x]
    if len(given) != 1:
        raise click.UsageError("Provide exactly one of --prompt, --prompt-file, --prompt-hash.")
    if prompt_hash:
        return eval_runner.registry.load(prompt_hash)
    text = prompt if prompt else Path(prompt_file).read_text().strip()
    return eval_runner.registry.save(text)


def _avg_score(store, run_id: str) -> float:
    scores = store.get_scores(run_id)
    return sum(s.value for s in scores) / len(scores) if scores else 0.0


@click.group()
@click.option("--db", default="results.db", help="Path to SQLite results DB")
@click.pass_context
def cli(ctx, db):
    """LLM Eval Harness — structured evaluation + self-improving prompt optimisation."""
    ctx.ensure_object(dict)
    ctx.obj["db"] = db


# ---------------------------------------------------------------- run / estimate

@cli.command()
@click.option("--prompt", default=None, help="Inline system prompt text")
@click.option("--prompt-file", type=click.Path(exists=True), default=None)
@click.option("--prompt-hash", default=None, help="Run an existing registry prompt")
@click.option("--cases", required=True, help="Path to YAML cases file")
@click.option("--model", required=True)
@click.option("--runner-type", default="anthropic", type=click.Choice(["anthropic", "ollama"]))
@click.option("--registry", default="prompts/")
@click.option("--budget", default=None, type=float, help="Hard USD cap — run aborts past this")
@click.option("--concurrency", default=4, show_default=True)
@click.option("--max-tokens", default=2048, show_default=True)
@click.option("--no-cache", is_flag=True, default=False, help="Bypass the response cache")
@click.option("--allow-holdout", is_flag=True, default=False)
@click.option("--yes", "-y", is_flag=True, default=False, help="Skip cost confirmation")
@click.pass_context
def run(ctx, prompt, prompt_file, prompt_hash, cases, model, runner_type, registry,
        budget, concurrency, max_tokens, no_cache, allow_holdout, yes):
    """Run one evaluation: prompt x cases x model."""
    eval_runner = EvalRunner(store_path=Path(ctx.obj["db"]), registry_path=Path(registry))
    version = _resolve_prompt(eval_runner, prompt, prompt_file, prompt_hash)
    model_runner = _make_runner(runner_type, model, max_tokens)
    test_cases = _load_cases(cases)
    if not allow_holdout:
        test_cases = [c for c in test_cases if c.split == Split.TRAIN]

    estimate = eval_runner.estimate_cost(test_cases, model_runner, version.system_prompt)
    console.print(f"Prompt [bold]{version.hash}[/bold] · {len(test_cases)} cases · "
                  f"{model} · est. ≤ ${estimate:.4f}")
    if not yes and budget is None and estimate > 5.0:
        click.confirm(f"Estimated cost ${estimate:.2f} — continue?", abort=True)

    def progress(event):
        cached = " [dim](cached)[/dim]" if event["cached"] else ""
        console.print(f"  {event['case_id']:<24} {event['score']:.2f}  "
                      f"${event['cost']:.4f}{cached}")

    run_id, cost = eval_runner.run(
        test_cases, model_runner, version,
        allow_holdout=allow_holdout, concurrency=concurrency,
        budget=budget, use_cache=not no_cache, on_case_done=progress,
    )
    meta = eval_runner.store.get_run_meta(run_id) or {}
    avg = _avg_score(eval_runner.store, run_id)
    status = meta.get("status", "completed")
    colour = "green" if status == "completed" else "yellow"
    console.print(f"\n[{colour}]Run {run_id} {status}[/{colour}] — "
                  f"avg score {avg:.3f} · cost ${cost:.4f}")


@cli.command()
@click.option("--prompt", default="", help="System prompt used for input-size estimate")
@click.option("--cases", required=True)
@click.option("--model", required=True)
@click.option("--runner-type", default="anthropic", type=click.Choice(["anthropic", "ollama"]))
@click.option("--max-output-tokens", default=512, show_default=True)
def estimate(prompt, cases, model, runner_type, max_output_tokens):
    """Pre-run cost estimate (upper bound) for a cases file on a model."""
    from evals.pricing import price_per_mtok
    from evals.runner import estimate_run_cost
    test_cases = _load_cases(cases)
    model_runner = _make_runner(runner_type, model)
    total = estimate_run_cost(test_cases, model_runner, prompt, max_output_tokens)
    in_p, out_p = price_per_mtok(model) if runner_type == "anthropic" else (0.0, 0.0)
    console.print(f"{len(test_cases)} cases · {model} "
                  f"(${in_p}/MTok in, ${out_p}/MTok out)")
    console.print(f"Estimated upper bound: [bold]${total:.4f}[/bold]")


# ---------------------------------------------------------------- inspection

@cli.command("runs")
@click.pass_context
def list_runs_cmd(ctx):
    """List all runs."""
    from evals.store import ResultsStore
    store = ResultsStore(Path(ctx.obj["db"]))
    table = Table(box=None)
    for col in ("run", "kind", "status", "prompt", "model", "cases", "avg", "cost", "when"):
        table.add_column(col)
    for r in store.list_runs():
        table.add_row(
            r["run_id"], r["kind"], r["status"], r["prompt_hash"][:12], r["model"],
            str(r["case_count"]), f"{r['avg_score']:.3f}", f"${r['total_cost']:.4f}",
            r["created_at"][:16],
        )
    console.print(table)


@cli.command()
@click.argument("run_id")
@click.pass_context
def show(ctx, run_id):
    """Show per-case detail for a run."""
    from evals.store import ResultsStore
    store = ResultsStore(Path(ctx.obj["db"]))
    outputs = store.get_outputs(run_id)
    if not outputs:
        raise click.ClickException(f"Run {run_id!r} not found")
    scores = {s.case_id: s for s in store.get_scores(run_id)}
    for o in sorted(outputs, key=lambda x: x.case_id):
        s = scores.get(o.case_id)
        console.print(f"[bold]{o.case_id}[/bold]  score={s.value:.2f}" if s
                      else f"[bold]{o.case_id}[/bold]  unscored")
        if o.input:
            console.print(f"  [dim]in :[/dim] {o.input[:160]}")
        console.print(f"  [dim]out:[/dim] {o.output[:160]}")
        if s and s.reasoning:
            console.print(f"  [dim]why:[/dim] {s.reasoning[:160]}")
    console.print(f"\navg {_avg_score(store, run_id):.3f} · "
                  f"cost ${store.get_run_cost(run_id):.4f}")


@cli.command("prompts")
@click.option("--registry", default="prompts/")
def list_prompts_cmd(registry):
    """List prompt versions and their gate status."""
    from evals.registry import PromptRegistry
    table = Table(box=None)
    for col in ("hash", "status", "origin", "parent", "created", "notes"):
        table.add_column(col)
    for v in PromptRegistry(Path(registry)).list_all():
        style = {"approved": "green", "rejected": "red"}.get(v.status, "yellow")
        table.add_row(
            v.hash, f"[{style}]{v.status}[/{style}]", v.origin,
            v.parent_hash or "—", v.created_at[:16], (v.optimizer_notes or "")[:48],
        )
    console.print(table)


@cli.command()
@click.argument("prompt_hash")
@click.option("--registry", default="prompts/")
def approve(prompt_hash, registry):
    """Approve a candidate prompt (human gate)."""
    from evals.registry import PromptRegistry
    v = PromptRegistry(Path(registry)).approve(prompt_hash)
    console.print(f"[green]Approved[/green] {v.hash}")


@cli.command()
@click.argument("prompt_hash")
@click.option("--registry", default="prompts/")
def reject(prompt_hash, registry):
    """Reject a candidate prompt."""
    from evals.registry import PromptRegistry
    v = PromptRegistry(Path(registry)).reject(prompt_hash)
    console.print(f"[red]Rejected[/red] {v.hash}")


@cli.command()
@click.argument("run_id")
@click.option("--registry", default="prompts/")
@click.option("-o", "--output", default=None, help="Write to file instead of stdout")
@click.pass_context
def report(ctx, run_id, registry, output):
    """Generate a markdown report for a run."""
    from evals.registry import PromptRegistry
    from evals.report import run_report_md
    from evals.store import ResultsStore
    md = run_report_md(
        ResultsStore(Path(ctx.obj["db"])), PromptRegistry(Path(registry)), run_id
    )
    if output:
        Path(output).write_text(md)
        console.print(f"Wrote {output}")
    else:
        click.echo(md)


# ---------------------------------------------------------------- feedback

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


# ---------------------------------------------------------------- loop

@cli.command()
@click.option("--prompt", required=True, help="Initial system prompt text")
@click.option("--cases", required=True, help="Path to YAML cases file")
@click.option("--model", required=True, help="Model identifier to test")
@click.option("--runner-type", default="anthropic", type=click.Choice(["anthropic", "ollama"]))
@click.option("--optimizer-model", default="claude-opus-4-8", show_default=True)
@click.option("--max-iterations", default=5, show_default=True)
@click.option("--improvement-threshold", default=0.02, show_default=True)
@click.option("--registry", default="prompts/", help="Prompt registry directory")
@click.option("--budget", default=None, type=float, help="Max USD spend before aborting")
@click.option("--concurrency", default=4, show_default=True)
@click.option("--no-cache", is_flag=True, default=False)
@click.option("--no-interactive", is_flag=True, default=False, help="Skip human approval prompts (CI mode)")
@click.pass_context
def loop(ctx, prompt, cases, model, runner_type, optimizer_model, max_iterations,
         improvement_threshold, registry, budget, concurrency, no_cache, no_interactive):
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
        est = eval_runner.estimate_cost(train_cases, model_runner, current_version.system_prompt)
        console.print(f"  Estimated cost: ≤ ${est:.4f}")

        remaining_budget = (budget - total_spent) if budget else None
        run_id, cost = eval_runner.run(
            cases=train_cases, runner=model_runner, prompt_version=current_version,
            concurrency=concurrency, budget=remaining_budget,
            use_cache=not no_cache, kind="loop",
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

        candidate = eval_runner.registry.save(
            new_prompt_text,
            parent_hash=current_version.hash,
            optimizer_notes=f"Iteration {iteration}, avg_score={avg_score:.3f}",
            origin="optimizer",
        )

        if no_interactive:
            console.print(f"  [yellow]CI mode: saved candidate {candidate.hash} for later review.[/yellow]")
            continue

        promote = click.confirm("\n  Promote this prompt?", default=False)
        if not promote:
            console.print(f"  [yellow]Left as candidate {candidate.hash} — review later with "
                          f"`evalharness approve/reject`.[/yellow]")
            continue

        current_version = eval_runner.registry.approve(candidate.hash)
        console.print(f"  [green]Promoted -> {current_version.hash}[/green]")

    if holdout_cases:
        console.print("\n[bold]Holdout evaluation...[/bold]")
        holdout_run_id, holdout_cost = eval_runner.run(
            cases=holdout_cases, runner=model_runner,
            prompt_version=current_version, allow_holdout=True,
            concurrency=concurrency, use_cache=not no_cache, kind="loop",
        )
        total_spent += holdout_cost
        holdout_scores = eval_runner.store.get_scores(holdout_run_id)
        holdout_avg = sum(s.value for s in holdout_scores) / len(holdout_scores) if holdout_scores else 0.0
        console.print(f"  Holdout avg: {holdout_avg:.3f} | cost: ${holdout_cost:.4f}")

    console.print(f"\n[bold green]Done.[/bold green] Total spend: ${total_spent:.4f}")
    console.print(f"Final prompt hash: {current_version.hash}")


# ---------------------------------------------------------------- drift / ci

@cli.command("detect-drift")
@click.option("--prompt-hash", required=True)
@click.option("--cases", required=True)
@click.option("--model", required=True)
@click.option("--runner-type", default="anthropic", type=click.Choice(["anthropic", "ollama"]))
@click.option("--registry", default="prompts/")
@click.option("--threshold", default=0.05, show_default=True)
@click.pass_context
def detect_drift(ctx, prompt_hash, cases, model, runner_type, registry, threshold):
    """Re-run a prompt hash (cache bypassed) and compare to its historical baseline."""
    db_path = Path(ctx.obj["db"])
    eval_runner = EvalRunner(store_path=db_path, registry_path=Path(registry))
    model_runner = _make_runner(runner_type, model)
    test_cases = _load_cases(cases)
    version = eval_runner.registry.load(prompt_hash)

    run_id, cost = eval_runner.run(
        cases=test_cases, runner=model_runner, prompt_version=version,
        allow_holdout=True, use_cache=False, kind="drift",
    )
    new_scores = eval_runner.store.get_scores(run_id)
    new_avg = sum(s.value for s in new_scores) / len(new_scores) if new_scores else 0.0

    prev_scores = eval_runner.store.get_scores_for_prompt(prompt_hash)
    prev_values = [s.value for s in prev_scores if s.run_id != run_id]
    if prev_values:
        prev_avg = sum(prev_values) / len(prev_values)
        delta = new_avg - prev_avg
        if abs(delta) >= threshold:
            console.print(f"[bold yellow]Drift detected![/bold yellow] D={delta:+.3f} "
                          f"(prev={prev_avg:.3f} -> now={new_avg:.3f})")
            ctx.exit(2)
        else:
            console.print(f"[green]No significant drift.[/green] D={delta:+.3f}")
    else:
        console.print(f"No prior runs for {prompt_hash}. Baseline set: {new_avg:.3f}")


@cli.command()
@click.option("--prompt-file", type=click.Path(exists=True), default=None)
@click.option("--prompt-hash", default=None)
@click.option("--cases", required=True)
@click.option("--model", required=True)
@click.option("--runner-type", default="anthropic", type=click.Choice(["anthropic", "ollama"]))
@click.option("--registry", default="prompts/")
@click.option("--min-score", required=True, type=float, help="Fail (exit 1) below this average")
@click.option("--budget", default=None, type=float)
@click.pass_context
def ci(ctx, prompt_file, prompt_hash, cases, model, runner_type, registry, min_score, budget):
    """Regression gate for CI: run the suite, exit 1 if average score < --min-score."""
    eval_runner = EvalRunner(store_path=Path(ctx.obj["db"]), registry_path=Path(registry))
    version = _resolve_prompt(eval_runner, None, prompt_file, prompt_hash)
    model_runner = _make_runner(runner_type, model)
    test_cases = [c for c in _load_cases(cases) if c.split == Split.TRAIN]

    run_id, cost = eval_runner.run(
        cases=test_cases, runner=model_runner, prompt_version=version,
        budget=budget, kind="eval",
    )
    avg = _avg_score(eval_runner.store, run_id)
    passed = avg >= min_score
    colour = "green" if passed else "red"
    console.print(f"[{colour}]{'PASS' if passed else 'FAIL'}[/{colour}] "
                  f"avg {avg:.3f} (gate {min_score:.3f}) · run {run_id} · ${cost:.4f}")
    if not passed:
        ctx.exit(1)


# ---------------------------------------------------------------- web / demo

@cli.command()
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8000, show_default=True)
@click.option("--registry", default="prompts/")
@click.option("--cases", default="examples/cases.yaml")
@click.pass_context
def web(ctx, host, port, registry, cases):
    """Launch the web dashboard."""
    import os
    import uvicorn
    os.environ["EVAL_DB_PATH"] = ctx.obj["db"]
    os.environ["EVAL_REGISTRY_PATH"] = registry
    os.environ["EVAL_CASES_PATH"] = cases
    console.print(f"Dashboard: [bold]http://{host}:{port}[/bold]")
    uvicorn.run("evals.web.app:app", host=host, port=port, log_level="warning")


@cli.command()
@click.option("--registry", default="prompts/")
@click.pass_context
def demo(ctx, registry):
    """Seed demo data so the dashboard has something to show."""
    from evals.demo import seed
    stats = seed(Path(ctx.obj["db"]), Path(registry))
    console.print(f"[green]Seeded[/green] {stats['prompts']} prompts · {stats['runs']} runs · "
                  f"{stats['outputs']} outputs")
    console.print(f"Candidate awaiting review: [bold]{stats['candidate']}[/bold]")
    console.print("Next: [bold]evalharness web[/bold]")
