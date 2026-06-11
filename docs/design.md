# Eval/HARNESS — design notes (v1)

Date: 2026-06-11. Status: shipped.

## What this is

A local-first harness for evaluating LLM applications and iterating on their
prompts with a human-approved optimization loop. Single user, single machine,
no accounts. State = one SQLite file + a directory of JSON prompt versions.

## Decisions

**Two providers, on purpose.** Anthropic (official SDK) and Ollama (httpx).
A provider zoo adds maintenance surface without teaching the harness anything
new; the `ModelRunner` protocol (`complete`, `estimate_cost`, `model`) keeps
the door open.

**Single-turn scope.** One input → one output → one scorer per case. Multi-turn
and tool-use traces change the data model fundamentally; deferred.

**One scorer per case.** A case states its own pass criterion (rubric). Mixed
suites are expressed as different cases, not stacked scorers.

**Content-addressed prompts.** `sha256(text)[:12]` is the identity. Identical
text → identical hash, lineage via `parent_hash`. Registry is one JSON file per
version — diffable, greppable, committable.

**The human gate is a status field.** `candidate → approved | rejected`,
flipped only by an explicit human action (CLI or dashboard). Human-written
prompts are implicitly approved; optimizer output never is.

**Cache by exact request.** Key = `sha256(model ⊕ system ⊕ user)`. Re-running
an unchanged suite is free. Drift detection bypasses the cache by definition —
its whole point is fresh samples.

**Budget is a gate, not a meter.** The runner stops launching completions once
recorded spend crosses the cap; in-flight calls finish and bill. Run is marked
`aborted_budget`.

**Costs are estimates of record.** Token counts come from provider responses;
prices from a static table (overridable via `EVAL_PRICING_JSON`). Unknown
models price at Opus tier so surprises are pleasant ones.

**Semantic scoring without torch.** Backend chain: sentence-transformers (if
installed) → Ollama embeddings (if reachable) → lexical token-F1. The default
install stays light; the scorer records which backend produced each score.

**Errors are data.** A failed completion records `[ERROR] …` as the output and
0.0 as the score with the exception in `reasoning` — runs don't crash, and
failures stay visible in the history.

**No frontend build step.** The dashboard is static HTML/CSS/JS served by
FastAPI. GSAP and three.js load from CDN as progressive enhancement: offline,
ad-blocked, or `prefers-reduced-motion` users get the identical functional UI.

## Data model

```
outputs(run_id, case_id, prompt_hash, model, input, output, tokens, cost, cached)
scores(run_id, case_id, scorer_type, value, reasoning)
feedback(run_id, case_id, rating, notes, created_at)
runs(run_id, kind: eval|loop|drift, prompt_hash, model, status, created_at)
response_cache(key, model, output, tokens)
prompts/<hash>.json (system_prompt, parent_hash, origin, status, notes)
```

`avg_score` and drift baselines are derived at query time — no denormalised
aggregates to go stale.

## The loop

```
evaluate → worst 5 cases + recency-weighted feedback → optimizer model proposes
→ saved as candidate → HUMAN GATE → approved? becomes baseline : stays in queue
→ plateau detector (2 dry iterations) or budget cap ends the loop
→ optional holdout evaluation at the end (holdout cases never drive proposals)
```
