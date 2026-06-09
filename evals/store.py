import sqlite3
from dataclasses import asdict
from pathlib import Path
from evals.schema import RunOutput, Score, FeedbackEntry, ScoreType, FeedbackRating


class ResultsStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self):
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS outputs (
                run_id TEXT, case_id TEXT, prompt_hash TEXT, model TEXT,
                output TEXT, input_tokens INTEGER, output_tokens INTEGER,
                cost_usd REAL, created_at TEXT,
                PRIMARY KEY (run_id, case_id)
            );
            CREATE TABLE IF NOT EXISTS scores (
                run_id TEXT, case_id TEXT, scorer_type TEXT,
                value REAL, reasoning TEXT,
                PRIMARY KEY (run_id, case_id, scorer_type)
            );
            CREATE TABLE IF NOT EXISTS feedback (
                run_id TEXT, case_id TEXT, rating TEXT,
                notes TEXT, created_at TEXT,
                PRIMARY KEY (run_id, case_id)
            );
        """)
        self._conn.commit()

    def save_output(self, output: RunOutput):
        d = asdict(output)
        self._conn.execute(
            "INSERT OR REPLACE INTO outputs VALUES (?,?,?,?,?,?,?,?,?)",
            list(d.values())
        )
        self._conn.commit()

    def save_score(self, score: Score):
        self._conn.execute(
            "INSERT OR REPLACE INTO scores VALUES (?,?,?,?,?)",
            [score.run_id, score.case_id, score.scorer_type.value, score.value, score.reasoning]
        )
        self._conn.commit()

    def save_feedback(self, fb: FeedbackEntry):
        self._conn.execute(
            "INSERT OR REPLACE INTO feedback VALUES (?,?,?,?,?)",
            [fb.run_id, fb.case_id, fb.rating.value, fb.notes, fb.created_at]
        )
        self._conn.commit()

    def get_outputs(self, run_id: str) -> list[RunOutput]:
        rows = self._conn.execute(
            "SELECT * FROM outputs WHERE run_id=?", [run_id]
        ).fetchall()
        return [RunOutput(**dict(r)) for r in rows]

    def get_scores(self, run_id: str) -> list[Score]:
        rows = self._conn.execute(
            "SELECT * FROM scores WHERE run_id=?", [run_id]
        ).fetchall()
        return [
            Score(
                scorer_type=ScoreType(r["scorer_type"]),
                **{k: v for k, v in dict(r).items() if k != "scorer_type"}
            )
            for r in rows
        ]

    def get_feedback(self, run_id: str) -> list[FeedbackEntry]:
        rows = self._conn.execute(
            "SELECT * FROM feedback WHERE run_id=?", [run_id]
        ).fetchall()
        return [
            FeedbackEntry(
                rating=FeedbackRating(r["rating"]),
                **{k: v for k, v in dict(r).items() if k != "rating"}
            )
            for r in rows
        ]

    def get_run_cost(self, run_id: str) -> float:
        row = self._conn.execute(
            "SELECT COALESCE(SUM(cost_usd), 0) as total FROM outputs WHERE run_id=?",
            [run_id]
        ).fetchone()
        return row["total"]

    def get_scores_for_prompt(self, prompt_hash: str) -> list[Score]:
        rows = self._conn.execute("""
            SELECT s.* FROM scores s
            JOIN outputs o ON s.run_id = o.run_id AND s.case_id = o.case_id
            WHERE o.prompt_hash = ?
        """, [prompt_hash]).fetchall()
        return [
            Score(
                scorer_type=ScoreType(r["scorer_type"]),
                **{k: v for k, v in dict(r).items() if k != "scorer_type"}
            )
            for r in rows
        ]

    def list_runs(self) -> list[dict]:
        rows = self._conn.execute("""
            SELECT
                o.run_id,
                o.prompt_hash,
                o.model,
                COUNT(DISTINCT o.case_id) AS case_count,
                COALESCE(AVG(s.value), 0.0) AS avg_score,  -- one score per (run_id, case_id) in practice
                COALESCE(SUM(o.cost_usd), 0.0) AS total_cost,
                MAX(o.created_at) AS created_at
            FROM outputs o
            LEFT JOIN scores s ON o.run_id = s.run_id AND o.case_id = s.case_id
            GROUP BY o.run_id, o.prompt_hash, o.model
            ORDER BY MAX(o.created_at) DESC
        """).fetchall()
        return [dict(r) for r in rows]
