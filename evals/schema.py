# evals/schema.py
from __future__ import annotations
import hashlib
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class ScoreType(str, Enum):
    EXACT_MATCH = "exact_match"
    SEMANTIC = "semantic"
    LLM_JUDGE = "llm_judge"
    STRUCTURED = "structured"


class FeedbackRating(str, Enum):
    THUMBS_UP = "thumbs_up"
    THUMBS_DOWN = "thumbs_down"


class Split(str, Enum):
    TRAIN = "train"
    HOLDOUT = "holdout"


class PromptStatus(str, Enum):
    CANDIDATE = "candidate"   # proposed (usually by the optimizer), awaiting human review
    APPROVED = "approved"     # passed the human gate
    REJECTED = "rejected"     # explicitly declined


@dataclass
class ScoringRubric:
    scorer_type: ScoreType
    judge_model: Optional[str] = None   # required when scorer_type == LLM_JUDGE
    json_schema: Optional[dict] = None  # required when scorer_type == STRUCTURED
    dimensions: list = field(default_factory=list)


@dataclass
class TestCase:
    id: str
    input_template: str
    variables: dict
    expected_output: Optional[str]
    rubric: ScoringRubric
    split: Split = Split.TRAIN
    tags: list = field(default_factory=list)

    def render_input(self) -> str:
        result = self.input_template
        for key, value in self.variables.items():
            result = result.replace(f"{{{{{key}}}}}", value)
        missing = re.findall(r"\{\{(\w+)\}\}", result)
        if missing:
            raise KeyError(f"Missing template variables: {missing}")
        return result


@dataclass
class PromptVersion:
    hash: str
    system_prompt: str
    created_at: str
    parent_hash: Optional[str] = None
    optimizer_notes: Optional[str] = None
    origin: str = "human"        # "human" | "optimizer"
    status: str = "candidate"    # see PromptStatus

    @staticmethod
    def from_prompt(
        system_prompt: str,
        parent_hash: Optional[str] = None,
        optimizer_notes: Optional[str] = None,
        origin: str = "human",
        status: Optional[str] = None,
    ) -> "PromptVersion":
        from datetime import datetime, timezone
        h = hashlib.sha256(system_prompt.encode()).hexdigest()[:12]
        if status is None:
            # Human-written prompts pass the gate implicitly; optimizer
            # proposals must be reviewed before promotion.
            status = PromptStatus.APPROVED.value if origin == "human" else PromptStatus.CANDIDATE.value
        return PromptVersion(
            hash=h,
            system_prompt=system_prompt,
            created_at=datetime.now(timezone.utc).isoformat(),
            parent_hash=parent_hash,
            optimizer_notes=optimizer_notes,
            origin=origin,
            status=status,
        )


@dataclass
class RunOutput:
    run_id: str
    case_id: str
    prompt_hash: str
    model: str
    output: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    created_at: str
    cached: bool = False
    input: str = ""


@dataclass
class Score:
    run_id: str
    case_id: str
    scorer_type: ScoreType
    value: float        # 0.0–1.0
    reasoning: Optional[str] = None


@dataclass
class FeedbackEntry:
    run_id: str
    case_id: str
    rating: FeedbackRating
    created_at: str     # ISO8601 — used for recency weighting in optimizer
    notes: Optional[str] = None
