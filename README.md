# LLM Eval Harness

Structured evaluation + self-improving prompt optimisation for LLM applications.

## Features

- **Multi-model runner** — Anthropic API and Ollama (local, no API key required)
- **Four scorer types** — exact match, semantic similarity, LLM-as-judge, JSON schema validation
- **Full lineage** — every output stamped with prompt hash, run ID, model, cost
- **Self-learning loop** — optimizer proposes new prompts from failure analysis + user feedback
- **Human gate** — no prompt promoted without approval
- **Model drift detection** — re-run any historical prompt hash and compare to baseline
- **Cost tracking** — pre-run estimates and per-run actuals

## Install

```bash
pip install -e ".[dev]"
```

## Quick Start

```bash
eval --db results.db loop \
  --prompt "You are a helpful assistant." \
  --cases examples/cases.yaml \
  --model claude-haiku-4-5 \
  --runner-type anthropic \
  --max-iterations 5
```

## Commands

| Command | Description |
|---|---|
| `eval loop` | Run self-learning optimization loop |
| `eval feedback` | Record thumbs up/down on an output |
| `eval detect-drift` | Compare current model behaviour to historical baseline |

## Runners

| Type | Flag | Requires |
|---|---|---|
| Anthropic | `--runner-type anthropic` | `ANTHROPIC_API_KEY` env var |
| Ollama (local) | `--runner-type ollama` | Ollama running on `localhost:11434` |

## Scorer Types

| Type | Key | Use when |
|---|---|---|
| Exact match | `exact_match` | Output must match expected string exactly |
| Semantic | `semantic` | Output meaning should match expected |
| LLM judge | `llm_judge` | Rubric-based quality scoring by a separate model |
| Structured | `structured` | Output must be valid JSON matching a schema |

## Scope

v1 is **single-turn only** — one input, one output per test case.
