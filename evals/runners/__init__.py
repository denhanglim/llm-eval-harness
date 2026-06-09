# evals/runners/__init__.py
from evals.runners.anthropic import AnthropicRunner
from evals.runners.ollama import OllamaRunner

__all__ = ["AnthropicRunner", "OllamaRunner"]
