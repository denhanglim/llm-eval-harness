# Eval/HARNESS

**Structured evaluation + self-improving prompt optimisation for LLM applications.**

Every output scored, costed and stamped with its prompt hash. The optimizer proposes
better prompts from failure analysis and human feedback — but nothing ships without
your approval. Local-first: one SQLite file, a JSON prompt registry, and a web
dashboard. No accounts, no cloud, no build step.

![dashboard](docs/screenshot-overview.png)

## Features

- **Multi-model runner** — Anthropic API and Ollama (local, no API key required),
  run concurrently with retries and refusal handling
- **Four scorer types** — exact match, semantic similarity, LLM-as-judge, JSON
  schema validation
- **Full lineage** — every output stamped with prompt hash, run ID, model, rendered
  input, token counts and cost; prompts are content-addressed with parent links
- **Self-learning loop** — the optimizer proposes new prompts from failure analysis
  + recency-weighted user feedback
- **Human gate** — optimizer proposals are `candidate` until you approve or reject
  them (CLI or dashboard); nothing is promoted silently
- **Model drift detection** — re-run any historical prompt hash (cache bypassed)
  and compare against its baseline; exits non-zero on drift for cron/CI use
- **Cost control** — pre-run estimates, per-run actuals, a response cache so
  repeat runs are free, and a hard budget cap that aborts a runaway run
- **CI gate** — `evalharness ci --min-score 0.8` fails the pipeline when quality
  regresses
- **Web dashboard** — runs, per-case detail with 👍/👎 feedback, prompt lineage,
  a live optimization loop with promote/skip gates, drift cards and spend breakdown

## Install

```bash
git clone https://github.com/dennislimbu/llm-eval-harness
cd llm-eval-harness
pip install -e .
```

Optional extras:

```bash
pip install -e ".[semantic]"   # sentence-transformers embeddings (pulls in torch)
pip install -e ".[dev]"        # pytest, ruff
```

The semantic scorer works out of the box without extras: it uses Ollama embeddings
when an Ollama server is reachable, and falls back to lexical token-F1 otherwise.

## 60-second tour (no API key needed)

```bash
evalharness demo   # seed sample data
evalharness web    # open http://127.0.0.1:8000
```

The demo seeds a support-triage eval: a 4-version prompt lineage, six runs across
three models, a candidate awaiting your review, and a drift regression to inspect.

## Quick start (real evals)

```bash
export ANTHROPIC_API_KEY=sk-ant-…   # or use --runner-type ollama, no key needed

# One evaluation run
evalharness run \
  --prompt "You are a helpful, concise assistant." \
  --cases examples/cases.yaml \
  --model claude-haiku-4-5

# The self-learning loop: eval → analyse failures → propose → your verdict
evalharness loop \
  --prompt "You are a helpful, concise assistant." \
  --cases examples/cases.yaml \
  --model claude-haiku-4-5 \
  --max-iterations 5 \
  --budget 2.00
```

## Commands

| Command | Description |
|---|---|
| `evalharness run` | One eval run: prompt × cases × model (concurrent, cached, budget-capped) |
| `evalharness loop` | Self-learning optimization loop with the human gate |
| `evalharness runs` / `show` / `report` | Inspect history; `report` renders markdown |
| `evalharness prompts` / `approve` / `reject` | The human gate from the terminal |
| `evalharness estimate` | Pre-run cost upper bound |
| `evalharness detect-drift` | Re-run a prompt hash vs baseline; exit 2 on drift |
| `evalharness ci` | Regression gate: exit 1 below `--min-score` |
| `evalharness feedback` | Record 👍/👎 on an output (feeds the optimizer) |
| `evalharness web` | Launch the dashboard |
| `evalharness demo` | Seed sample data |

## Cases file

```yaml
cases:
  - id: extract-001
    input_template: "Extract the name and age as JSON: {{text}}"
    variables:
      text: "Alice is 30 and works as an engineer."
    rubric:
      scorer_type: structured
      json_schema:
        type: object
        properties: { name: {type: string}, age: {type: integer} }
        required: [name, age]
    split: train          # or holdout — excluded from optimization
    tags: [extraction]
```

Scorers: `exact_match`, `semantic`, `llm_judge` (set `judge_model`, must differ
from the tested model), `structured` (set `json_schema`).

## Runners

| Type | Flag | Requires |
|---|---|---|
| Anthropic | `--runner-type anthropic` | `ANTHROPIC_API_KEY` |
| Ollama (local) | `--runner-type ollama` | Ollama on `localhost:11434` |

Pricing is built in for current Anthropic models and pessimistic for unknown ones.
Override or extend: `EVAL_PRICING_JSON='{"my-model": [2.5, 10.0]}'` ($/MTok in, out).

## How the human gate works

1. `evalharness loop` evaluates your prompt and collects the worst-scoring cases
   plus any 👍/👎 feedback.
2. The optimizer model rewrites the prompt. The proposal is saved to the registry
   as a **candidate** — visible in `evalharness prompts` and the dashboard.
3. You promote it (CLI confirm, `evalharness approve <hash>`, or the dashboard
   button) — or reject it. Only approved prompts become the new baseline.

Prompts are content-addressed (`sha256[:12]`), so the same text always has the
same hash, and every version records its parent — full lineage, forever.

## Drift detection in CI

```yaml
- name: Nightly drift check
  run: |
    evalharness detect-drift \
      --prompt-hash a1b2c3d4e5f6 \
      --cases evals/cases.yaml \
      --model claude-haiku-4-5
  # exit 2 → drift detected, fails the job
```

`evalharness ci --min-score 0.8 --prompt-file prompt.txt --cases … --model …`
does the same for absolute quality gates on pull requests.

## Architecture

```
evals/
├── cli.py          # evalharness — click CLI
├── runner.py       # concurrent eval execution, cache, budget gate
├── runners/        # anthropic (SDK), ollama (httpx + retry)
├── scorers/        # exact_match, semantic, llm_judge, structured
├── optimizer.py    # failure analysis → prompt proposals
├── registry.py     # content-addressed prompt store + human gate
├── store.py        # SQLite: outputs, scores, feedback, runs, response cache
├── pricing.py      # $/MTok table + overrides
├── demo.py         # sample data seeder
└── web/            # FastAPI + static dashboard (GSAP + three.js via CDN)
```

State lives next to your project: `results.db` (SQLite) and `prompts/` (one JSON
file per prompt version). Both are gitignore-able or committable — your call.

## Scope

v1 is **single-turn only** — one input, one output per test case. Multi-turn
conversations, tool-use traces and agent evals are out of scope for now.

## License

MIT
