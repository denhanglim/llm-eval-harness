# evals/runners/ollama.py
import httpx


class OllamaRunner:
    def __init__(self, model: str, base_url: str = "http://localhost:11434"):
        self.model = model
        self._base_url = base_url.rstrip("/")

    def complete(self, system_prompt: str, user_message: str) -> tuple[str, int, int]:
        response = httpx.post(
            f"{self._base_url}/api/chat",
            json={
                "model": self.model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
            },
            timeout=120.0,
        )
        response.raise_for_status()
        data = response.json()
        output = data["message"]["content"]
        in_tok = data.get("prompt_eval_count", 0)
        out_tok = data.get("eval_count", 0)
        return output, in_tok, out_tok

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        return 0.0  # local inference, no API cost
