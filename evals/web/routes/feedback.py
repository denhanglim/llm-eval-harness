from datetime import datetime, timezone
from typing import Literal, Optional
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from evals.web.deps import get_store
from evals.store import ResultsStore
from evals.schema import FeedbackEntry, FeedbackRating

router = APIRouter()


class FeedbackRequest(BaseModel):
    run_id: str
    case_id: str
    rating: Literal["thumbs_up", "thumbs_down"]
    notes: Optional[str] = None


@router.post("/api/feedback")
def save_feedback(req: FeedbackRequest, store: ResultsStore = Depends(get_store)):
    entry = FeedbackEntry(
        run_id=req.run_id,
        case_id=req.case_id,
        rating=FeedbackRating(req.rating),
        notes=req.notes,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    store.save_feedback(entry)
    return {"saved": True}
