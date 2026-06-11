# evals/demo.py
"""Seed a demo database + prompt registry so the harness has something to show
immediately after cloning: run `evalharness demo` then `evalharness web`."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from evals.pricing import cost_usd
from evals.registry import PromptRegistry
from evals.schema import FeedbackEntry, FeedbackRating, RunOutput, Score, ScoreType
from evals.store import ResultsStore

_PROMPT_V1 = (
    "You are a support triage assistant. Read the ticket and respond with the "
    "requested classification, summary or extraction."
)
_PROMPT_V2 = _PROMPT_V1 + (
    "\nGround every answer strictly in the ticket text. If a fact is not in the "
    "ticket, say so instead of inventing it."
)
_PROMPT_V3 = _PROMPT_V2 + (
    "\nWhen the task asks for structured output, respond with valid JSON only — "
    "no prose, no code fences."
)
_PROMPT_REJECTED = _PROMPT_V1 + (
    "\nBe extremely thorough and explain your reasoning step by step in detail."
)

# (case_id, scorer_type, input, good output, weak output)
_CASES = [
    ("triage-001", ScoreType.EXACT_MATCH,
     "Classify priority (low/medium/high): 'Production checkout is down for all users.'",
     "high", "medium"),
    ("triage-002", ScoreType.EXACT_MATCH,
     "Classify priority (low/medium/high): 'Typo on the pricing page footer.'",
     "low", "I would say this is a low priority issue."),
    ("summary-001", ScoreType.SEMANTIC,
     "Summarise in one sentence: 'Customer reports the invoice PDF renders blank in "
     "Safari 17 but works in Chrome. Started after the 2.41 release.'",
     "Invoice PDFs render blank in Safari 17 since release 2.41, but work in Chrome.",
     "The customer has a problem with PDFs."),
    ("summary-002", ScoreType.SEMANTIC,
     "Summarise in one sentence: 'User asks to merge two workspace accounts created "
     "with the same email via SSO and password signup.'",
     "User wants two same-email workspace accounts (SSO and password) merged.",
     "Account issue reported by a user about workspaces and emails and SSO."),
    ("extract-001", ScoreType.STRUCTURED,
     "Extract as JSON {product, version, severity}: 'Sync Engine v3.2 crashes on "
     "startup, blocking all syncs.'",
     '{"product": "Sync Engine", "version": "3.2", "severity": "critical"}',
     'The JSON is: {"product": "Sync Engine"}'),
    ("extract-002", ScoreType.STRUCTURED,
     "Extract as JSON {name, plan}: 'Acme Corp on the Enterprise plan requests SSO.'",
     '{"name": "Acme Corp", "plan": "Enterprise"}',
     '```json\n{"name": "Acme Corp", "plan": "Enterprise"}\n```'),
    ("judge-001", ScoreType.LLM_JUDGE,
     "Draft a one-paragraph apology for the checkout outage, professional tone.",
     "We sincerely apologise for the checkout disruption you experienced today. The "
     "issue has been resolved, and we are adding safeguards to prevent a recurrence.",
     "Sorry about that! These things happen sometimes. Should be fine now probably."),
    ("judge-002", ScoreType.LLM_JUDGE,
     "Explain to a non-technical customer why their export was slow yesterday.",
     "Yesterday our export service handled an unusually large queue, so jobs waited "
     "longer than normal. Your data was never at risk, and exports are back to "
     "normal speed.",
     "There was high load on the batch pipeline due to queue backpressure in the "
     "worker pool shards."),
]

_JUDGE_REASONS_GOOD = [
    "Clear, professional, addresses the customer directly.",
    "Accurate and plain-language; no unexplained jargon.",
]
_JUDGE_REASONS_BAD = [
    "Tone too casual for an outage apology; hedging ('probably') undermines trust.",
    "Heavy jargon — a non-technical customer would not follow this.",
]


def seed(store_path: Path, registry_path: Path) -> dict:
    rng = random.Random(42)
    store = ResultsStore(store_path)
    registry = PromptRegistry(registry_path)
    now = datetime.now(timezone.utc)

    v1 = registry.save(_PROMPT_V1, origin="human")
    v2 = registry.save(
        _PROMPT_V2, parent_hash=v1.hash, origin="optimizer", status="approved",
        optimizer_notes="iter 1, avg 0.55 → 0.71 — hallucinated facts in summaries",
    )
    v3 = registry.save(
        _PROMPT_V3, parent_hash=v2.hash, origin="optimizer",
        optimizer_notes="iter 2, avg 0.71 → 0.83 — JSON wrapped in code fences",
    )
    registry.save(
        _PROMPT_REJECTED, parent_hash=v1.hash, origin="optimizer", status="rejected",
        optimizer_notes="iter 1 alternative — verbose answers regressed exact-match cases",
    )

    # (run_id, prompt, model, days_ago, mean_score, kind)
    plan = [
        ("demo-r01", v1, "claude-haiku-4-5", 6.0, 0.55, "eval"),
        ("demo-r02", v1, "llama3.2", 5.8, 0.42, "eval"),
        ("demo-r03", v2, "claude-haiku-4-5", 4.0, 0.71, "loop"),
        ("demo-r04", v2, "claude-sonnet-4-6", 3.0, 0.79, "eval"),
        ("demo-r05", v3, "claude-haiku-4-5", 2.0, 0.83, "loop"),
        ("demo-r06", v2, "claude-haiku-4-5", 0.1, 0.48, "drift"),
    ]

    for run_id, version, model, days_ago, mean, kind in plan:
        run_start = now - timedelta(days=days_ago)
        store.save_run_meta(run_id, kind=kind, prompt_hash=version.hash, model=model)
        for i, (case_id, scorer, input_text, good, weak) in enumerate(_CASES):
            if scorer in (ScoreType.EXACT_MATCH, ScoreType.STRUCTURED):
                value = 1.0 if rng.random() < mean else 0.0
            else:
                value = max(0.05, min(0.98, rng.gauss(mean, 0.1)))
            output = good if value >= 0.5 else weak
            in_tok = rng.randint(140, 420)
            out_tok = rng.randint(30, 160)
            created = (run_start + timedelta(minutes=i)).isoformat()
            store.save_output(RunOutput(
                run_id=run_id, case_id=case_id, prompt_hash=version.hash,
                model=model, output=output, input_tokens=in_tok,
                output_tokens=out_tok,
                cost_usd=0.0 if model.startswith("llama") else cost_usd(model, in_tok, out_tok),
                created_at=created, cached=False, input=input_text,
            ))
            reasoning = None
            if scorer == ScoreType.LLM_JUDGE:
                pool = _JUDGE_REASONS_GOOD if value >= 0.5 else _JUDGE_REASONS_BAD
                reasoning = rng.choice(pool)
            elif scorer == ScoreType.SEMANTIC:
                reasoning = "backend=lexical"
            elif scorer == ScoreType.STRUCTURED and value < 0.5:
                reasoning = "Output is not valid JSON"
            store.save_score(Score(
                run_id=run_id, case_id=case_id, scorer_type=scorer,
                value=round(value, 3), reasoning=reasoning,
            ))
        # Demo runs are already finished.
        store.update_run_status(run_id, "completed")

    for run_id, case_id, rating, notes in [
        ("demo-r03", "summary-001", FeedbackRating.THUMBS_UP, "Much tighter summary."),
        ("demo-r03", "judge-001", FeedbackRating.THUMBS_DOWN, "Still too informal."),
        ("demo-r05", "extract-002", FeedbackRating.THUMBS_UP, "Clean JSON, no fences."),
        ("demo-r05", "judge-002", FeedbackRating.THUMBS_UP, None),
    ]:
        store.save_feedback(FeedbackEntry(
            run_id=run_id, case_id=case_id, rating=rating, notes=notes,
            created_at=(now - timedelta(days=2)).isoformat(),
        ))

    return {
        "prompts": 4,
        "runs": len(plan),
        "outputs": len(plan) * len(_CASES),
        "candidate": v3.hash,
    }
