import os
from pathlib import Path
from evals.store import ResultsStore
from evals.registry import PromptRegistry


def get_store() -> ResultsStore:
    return ResultsStore(Path(os.getenv("EVAL_DB_PATH", "results.db")))


def get_registry() -> PromptRegistry:
    return PromptRegistry(Path(os.getenv("EVAL_REGISTRY_PATH", "prompts/")))


def get_cases_path() -> Path:
    return Path(os.getenv("EVAL_CASES_PATH", "examples/cases.yaml"))
