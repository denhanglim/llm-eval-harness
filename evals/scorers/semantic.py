# evals/scorers/semantic.py
"""Semantic similarity scorer.

Backend resolution order (first available wins):
1. sentence-transformers — optional extra: pip install "llm-eval-harness[semantic]"
2. Ollama embeddings    — local and free; model via EVAL_EMBED_MODEL (default nomic-embed-text)
3. Lexical token F1     — zero dependencies, always available

Force a backend with EVAL_EMBED_BACKEND=sentence-transformers|ollama|lexical.
"""
from __future__ import annotations

import math
import os
import re
from collections import Counter
from typing import Callable, Optional

from evals.schema import Score, ScoreType, TestCase

_WORD = re.compile(r"[a-z0-9']+")


def _tokens(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def lexical_f1(a: str, b: str) -> float:
    """Token-level F1 between two strings (SQuAD-style)."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 1.0 if ta == tb else 0.0
    counts_a, counts_b = Counter(ta), Counter(tb)
    overlap = sum((counts_a & counts_b).values())
    if overlap == 0:
        return 0.0
    precision = overlap / len(ta)
    recall = overlap / len(tb)
    return 2 * precision * recall / (precision + recall)


def _cosine(u: list[float], v: list[float]) -> float:
    dot = sum(a * b for a, b in zip(u, v))
    norm_u = math.sqrt(sum(a * a for a in u))
    norm_v = math.sqrt(sum(b * b for b in v))
    if norm_u == 0.0 or norm_v == 0.0:
        return 0.0
    return dot / (norm_u * norm_v)


SimilarityFn = Callable[[str, str], float]


class SemanticScorer:
    def __init__(self):
        self._backend: Optional[tuple[str, SimilarityFn]] = None

    def _resolve_backend(self) -> tuple[str, SimilarityFn]:
        if self._backend is not None:
            return self._backend
        forced = os.getenv("EVAL_EMBED_BACKEND", "").strip().lower() or None
        order = [forced] if forced else ["sentence-transformers", "ollama", "lexical"]
        for name in order:
            fn: Optional[SimilarityFn] = None
            if name in ("sentence-transformers", "st"):
                fn = self._try_sentence_transformers()
            elif name == "ollama":
                fn = self._try_ollama()
            elif name == "lexical":
                fn = lexical_f1
            if fn is not None:
                self._backend = (name, fn)
                return self._backend
        self._backend = ("lexical", lexical_f1)
        return self._backend

    @staticmethod
    def _try_sentence_transformers() -> Optional[SimilarityFn]:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError:
            return None
        model = SentenceTransformer(os.getenv("EVAL_ST_MODEL", "all-MiniLM-L6-v2"))

        def sim(a: str, b: str) -> float:
            embs = model.encode([a, b])
            return _cosine([float(x) for x in embs[0]], [float(x) for x in embs[1]])

        return sim

    @staticmethod
    def _try_ollama() -> Optional[SimilarityFn]:
        import httpx

        base = os.getenv("EVAL_OLLAMA_URL", "http://localhost:11434").rstrip("/")
        embed_model = os.getenv("EVAL_EMBED_MODEL", "nomic-embed-text")
        try:
            httpx.get(f"{base}/api/tags", timeout=2.0).raise_for_status()
        except Exception:
            return None

        def sim(a: str, b: str) -> float:
            response = httpx.post(
                f"{base}/api/embed",
                json={"model": embed_model, "input": [a, b]},
                timeout=60.0,
            )
            response.raise_for_status()
            embs = response.json()["embeddings"]
            return _cosine(embs[0], embs[1])

        return sim

    def score(self, run_id: str, case: TestCase, output: str) -> Score:
        if case.expected_output is None:
            raise ValueError(
                f"Case {case.id} has no expected_output — cannot use SemanticScorer"
            )
        name, sim = self._resolve_backend()
        value = max(0.0, min(1.0, sim(output, case.expected_output)))
        return Score(
            run_id=run_id,
            case_id=case.id,
            scorer_type=ScoreType.SEMANTIC,
            value=value,
            reasoning=f"backend={name}",
        )
