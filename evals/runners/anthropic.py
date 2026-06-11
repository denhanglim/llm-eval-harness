# evals/runners/anthropic.py
import anthropic

from evals.pricing import cost_usd


class CompletionRefused(RuntimeError):
    """The model declined the request (stop_reason == "refusal")."""


class AnthropicRunner:
    model: str = ""  # class-level default → hasattr resolves on bare __new__

    def __init__(self, model: str, api_key: str | None = None, max_tokens: int = 2048):
        self.model = model
        self.max_tokens = max_tokens
        self._client = anthropic.Anthropic(api_key=api_key, max_retries=3)

    def complete(self, system_prompt: str, user_message: str) -> tuple[str, int, int]:
        response = self._client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": user_message}],
        )
        if response.stop_reason == "refusal":
            raise CompletionRefused(f"{self.model} refused the request")
        text = "".join(b.text for b in response.content if getattr(b, "type", "text") == "text")
        return text, response.usage.input_tokens, response.usage.output_tokens

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        return cost_usd(self.model, input_tokens, output_tokens)
