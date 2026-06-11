# evals/runners/ollama.py
import time

import httpx


class OllamaRunner:
    model: str = ""

    def __init__(
        self,
        model: str,
        base_url: str = "http://localhost:11434",
        max_tokens: int = 2048,
        retries: int = 3,
    ):
        self.model = model
        self._base_url = base_url.rstrip("/")
        self.max_tokens = max_tokens
        self._retries = retries

    def _post(self, path: str, payload: dict) -> dict:
        last_error: Exception = RuntimeError("no attempts made")
        for attempt in range(self._retries):
            try:
                response = httpx.post(
                    f"{self._base_url}{path}", json=payload, timeout=120.0
                )
                response.raise_for_status()
                return response.json()
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < self._retries - 1:
                    time.sleep(2 ** attempt)
        raise last_error

    def complete(self, system_prompt: str, user_message: str) -> tuple[str, int, int]:
        data = self._post(
            "/api/chat",
            {
                "model": self.model,
                "stream": False,
                "options": {"num_predict": self.max_tokens},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
            },
        )
        output = data["message"]["content"]
        in_tok = data.get("prompt_eval_count", 0)
        out_tok = data.get("eval_count", 0)
        return output, in_tok, out_tok

    def embed(self, text: str, embed_model: str = "nomic-embed-text") -> list[float]:
        data = self._post("/api/embed", {"model": embed_model, "input": text})
        return data["embeddings"][0]

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        return 0.0  # local inference, no API cost
