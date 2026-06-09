# evals/runners/anthropic.py
import anthropic

# USD per token (as of 2026-06)
_PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-4-5":  (1e-6,   5e-6),
    "claude-sonnet-4-6": (3e-6,  15e-6),
    "claude-opus-4-8":   (15e-6, 75e-6),
}


class AnthropicRunner:
    model: str = ""  # class-level default → hasattr resolves on bare __new__

    def __init__(self, model: str, api_key: str | None = None):
        self.model = model
        self._client = anthropic.Anthropic(api_key=api_key)

    def complete(self, system_prompt: str, user_message: str) -> tuple[str, int, int]:
        response = self._client.messages.create(
            model=self.model,
            max_tokens=2048,
            system=system_prompt,
            messages=[{"role": "user", "content": user_message}],
        )
        return response.content[0].text, response.usage.input_tokens, response.usage.output_tokens

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        in_price, out_price = _PRICES.get(self.model, (3e-6, 15e-6))
        return input_tokens * in_price + output_tokens * out_price
