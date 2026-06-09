# evals/optimizer.py
import math
from datetime import datetime, timezone
from typing import Optional
import anthropic
from evals.schema import Score, RunOutput, FeedbackEntry, FeedbackRating


_OPTIMIZER_SYSTEM = (
    "You are a prompt engineer. Rewrite prompts to improve LLM output quality "
    "based on failure examples and user feedback."
)

_OPTIMIZER_TEMPLATE = """Current system prompt:
---
{current_prompt}
---

Worst-performing cases (output → score → reasoning):
{worst_cases_text}

User feedback signal: {feedback_text}

Rewrite the system prompt to address these failures. Respond with ONLY the new system prompt — no explanation, no markdown, just the raw prompt text."""


class PromptOptimizer:
    def __init__(self, optimizer_model: str = "claude-sonnet-4-6", api_key: Optional[str] = None):
        self.optimizer_model = optimizer_model
        self._client = anthropic.Anthropic(api_key=api_key)

    def _select_worst_cases(
        self,
        outputs: list[RunOutput],
        scores: list[Score],
        n: int = 5,
    ) -> list[tuple[RunOutput, Score]]:
        score_map = {s.case_id: s for s in scores}
        pairs = [(o, score_map[o.case_id]) for o in outputs if o.case_id in score_map]
        return sorted(pairs, key=lambda x: x[1].value)[:n]

    def _feedback_signal(self, feedback: list[FeedbackEntry]) -> float:
        if not feedback:
            return 0.0
        now = datetime.now(timezone.utc)
        total_weight = 0.0
        weighted_sum = 0.0
        for fb in feedback:
            ts = fb.created_at
            if not ts.endswith("Z") and "+" not in ts[10:]:
                ts = ts + "+00:00"
            ts = ts.replace("Z", "+00:00")
            age_days = (now - datetime.fromisoformat(ts)).days
            weight = math.exp(-age_days / 30)  # 30-day half-life
            value = 1.0 if fb.rating == FeedbackRating.THUMBS_UP else -1.0
            weighted_sum += weight * value
            total_weight += weight
        return weighted_sum / total_weight if total_weight > 0 else 0.0

    def propose(
        self,
        current_prompt: str,
        worst_cases: list[tuple[RunOutput, Score]],
        feedback_signal: Optional[float],
    ) -> str:
        if not worst_cases and feedback_signal is None:
            raise ValueError("Cannot propose with no signal — provide worst_cases or feedback_signal")

        worst_text = "\n".join(
            f"- Output: {o.output!r} | Score: {s.value:.2f} | Reasoning: {s.reasoning or 'n/a'}"
            for o, s in worst_cases
        ) or "(none)"

        feedback_text = (
            f"{feedback_signal:+.2f} (positive = users liked outputs, negative = disliked)"
            if feedback_signal is not None
            else "no feedback collected"
        )

        user_message = _OPTIMIZER_TEMPLATE.format(
            current_prompt=current_prompt,
            worst_cases_text=worst_text,
            feedback_text=feedback_text,
        )
        response = self._client.messages.create(
            model=self.optimizer_model,
            max_tokens=1024,
            system=_OPTIMIZER_SYSTEM,
            messages=[{"role": "user", "content": user_message}],
        )
        return response.content[0].text.strip()
