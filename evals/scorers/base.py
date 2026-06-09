# evals/scorers/base.py
from typing import Protocol
from evals.schema import Score, TestCase


class Scorer(Protocol):
    def score(self, run_id: str, case: TestCase, output: str) -> Score:
        ...
