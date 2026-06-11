# evals/report.py
"""Markdown report generation for a single run."""
from __future__ import annotations

from evals.registry import PromptRegistry
from evals.store import ResultsStore


def run_report_md(store: ResultsStore, registry: PromptRegistry, run_id: str) -> str:
    outputs = store.get_outputs(run_id)
    if not outputs:
        raise ValueError(f"Run {run_id!r} not found")
    scores = {s.case_id: s for s in store.get_scores(run_id)}
    feedback = {f.case_id: f for f in store.get_feedback(run_id)}
    meta = store.get_run_meta(run_id) or {}

    prompt_hash = outputs[0].prompt_hash
    model = outputs[0].model
    total_cost = sum(o.cost_usd for o in outputs)
    values = [scores[o.case_id].value for o in outputs if o.case_id in scores]
    avg = sum(values) / len(values) if values else 0.0
    cached = sum(1 for o in outputs if o.cached)

    lines = [
        f"# Run report — `{run_id}`",
        "",
        f"| | |",
        f"|---|---|",
        f"| Prompt | `{prompt_hash}` |",
        f"| Model | `{model}` |",
        f"| Kind | {meta.get('kind', 'eval')} |",
        f"| Status | {meta.get('status', 'completed')} |",
        f"| Cases | {len(outputs)} ({cached} cached) |",
        f"| Average score | **{avg:.3f}** |",
        f"| Cost | ${total_cost:.4f} |",
        "",
        "## Cases",
        "",
        "| Case | Score | Cost | Cached | Notes |",
        "|---|---:|---:|---|---|",
    ]
    for o in sorted(outputs, key=lambda x: x.case_id):
        s = scores.get(o.case_id)
        note = (s.reasoning or "") if s else ""
        lines.append(
            f"| {o.case_id} | {s.value:.2f} | ${o.cost_usd:.4f} "
            f"| {'yes' if o.cached else ''} | {note[:80]} |"
            if s else f"| {o.case_id} | — | ${o.cost_usd:.4f} | | unscored |"
        )

    failures = [o for o in outputs if o.case_id in scores and scores[o.case_id].value < 0.5]
    if failures:
        lines += ["", "## Failures", ""]
        for o in failures:
            s = scores[o.case_id]
            lines += [
                f"### {o.case_id} — {s.value:.2f}",
                "",
                f"**Input**\n\n> {(o.input or '(not recorded)')[:500]}",
                "",
                f"**Output**\n\n> {o.output[:500]}",
                "",
            ]
            if s.reasoning:
                lines.append(f"**Scorer notes:** {s.reasoning}\n")
            if o.case_id in feedback:
                fb = feedback[o.case_id]
                lines.append(f"**Human feedback:** {fb.rating.value} — {fb.notes or ''}\n")

    try:
        version = registry.load(prompt_hash)
        lines += [
            "## Prompt",
            "",
            f"Status: `{version.status}` · Origin: `{version.origin}`",
            "",
            "```",
            version.system_prompt,
            "```",
        ]
    except FileNotFoundError:
        pass

    return "\n".join(lines) + "\n"
