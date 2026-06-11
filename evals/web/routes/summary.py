from fastapi import APIRouter, Depends

from evals.registry import PromptRegistry
from evals.store import ResultsStore
from evals.web.deps import get_registry, get_store

router = APIRouter()


@router.get("/api/summary")
def get_summary(
    store: ResultsStore = Depends(get_store),
    registry: PromptRegistry = Depends(get_registry),
):
    summary = store.summary()
    prompts = registry.list_all()
    summary["prompts"] = len(prompts)
    summary["candidates"] = sum(1 for p in prompts if p.status == "candidate")
    summary["approved"] = sum(1 for p in prompts if p.status == "approved")
    summary["costs"] = store.costs()
    return summary
