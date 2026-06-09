# evals/scorers/semantic.py
from functools import cached_property
from evals.schema import Score, ScoreType, TestCase


class SemanticScorer:
    @cached_property
    def _model(self):
        from sentence_transformers import SentenceTransformer
        return SentenceTransformer("all-MiniLM-L6-v2")

    def score(self, run_id: str, case: TestCase, output: str) -> Score:
        if case.expected_output is None:
            raise ValueError(
                f"Case {case.id} has no expected_output — cannot use SemanticScorer"
            )
        import numpy as np
        embs = self._model.encode([output, case.expected_output])
        cos_sim = float(
            np.dot(embs[0], embs[1]) /
            (np.linalg.norm(embs[0]) * np.linalg.norm(embs[1]))
        )
        value = max(0.0, min(1.0, cos_sim))
        return Score(run_id=run_id, case_id=case.id, scorer_type=ScoreType.SEMANTIC, value=value)
