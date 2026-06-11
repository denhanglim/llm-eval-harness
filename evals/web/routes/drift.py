from fastapi import APIRouter, Depends

from evals.store import ResultsStore
from evals.web.deps import get_store

router = APIRouter()


@router.get("/api/drift")
def get_drift(store: ResultsStore = Depends(get_store)):
    return store.drift_report()
