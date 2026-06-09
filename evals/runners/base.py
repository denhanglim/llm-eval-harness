# evals/runners/base.py
from typing import Protocol


class ModelRunner(Protocol):
    model: str

    def complete(self, system_prompt: str, user_message: str) -> tuple[str, int, int]:
        """Returns (output_text, input_tokens, output_tokens)"""
        ...

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Returns estimated cost in USD"""
        ...
