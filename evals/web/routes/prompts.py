from dataclasses import asdict
from fastapi import APIRouter, Depends, HTTPException
from evals.web.deps import get_registry
from evals.registry import PromptRegistry

router = APIRouter()


@router.get("/api/prompts")
def list_prompts(registry: PromptRegistry = Depends(get_registry)):
    return [asdict(v) for v in registry.list_all()]


@router.get("/api/prompts/{prompt_hash}/lineage")
def get_lineage(prompt_hash: str, registry: PromptRegistry = Depends(get_registry)):
    try:
        chain = registry.list_lineage(prompt_hash)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"Prompt hash {prompt_hash!r} not found")
    return [asdict(v) for v in chain]
