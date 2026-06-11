import sqlite3
import threading
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from evals.schema import RunOutput, Score, FeedbackEntry, ScoreType, FeedbackRating


class ResultsStore:
    """SQLite-backed store for outputs, scores, feedback, run metadata and the
    response cache. All methods are thread-safe (single connection + lock)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._migrate()

    def _migrate(self):
        with self._lock:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS outputs (
                    run_id TEXT, case_id TEXT, prompt_hash TEXT, model TEXT,
                    output TEXT, input_tokens INTEGER, output_tokens INTEGER,
                    cost_usd REAL, created_at TEXT, cached INTEGER DEFAULT 0,
                    input TEXT DEFAULT '',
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
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY, kind TEXT DEFAULT 'eval',
                    prompt_hash TEXT, model TEXT,
                    status TEXT DEFAULT 'running', created_at TEXT
                );
                CREATE TABLE IF NOT EXISTS response_cache (
                    key TEXT PRIMARY KEY, model TEXT, output TEXT,
                    input_tokens INTEGER, output_tokens INTEGER, created_at TEXT
                );
            """)
            # Older databases predate the cached column.
            for ddl in (
                "ALTER TABLE outputs ADD COLUMN cached INTEGER DEFAULT 0",
                "ALTER TABLE outputs ADD COLUMN input TEXT DEFAULT ''",
            ):
                try:
                    self._conn.execute(ddl)
                except sqlite3.OperationalError:
                    pass
            self._conn.commit()

    # -- outputs / scores / feedback ------------------------------------------

    def save_output(self, output: RunOutput):
        with self._lock:
            self._conn.execute(
                """INSERT OR REPLACE INTO outputs
                   (run_id, case_id, prompt_hash, model, output, input_tokens,
                    output_tokens, cost_usd, created_at, cached, input)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                [output.run_id, output.case_id, output.prompt_hash, output.model,
                 output.output, output.input_tokens, output.output_tokens,
                 output.cost_usd, output.created_at, int(output.cached), output.input],
            )
            self._conn.commit()

    def save_score(self, score: Score):
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO scores VALUES (?,?,?,?,?)",
                [score.run_id, score.case_id, score.scorer_type.value,
                 score.value, score.reasoning],
            )
            self._conn.commit()

    def save_feedback(self, fb: FeedbackEntry):
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO feedback VALUES (?,?,?,?,?)",
                [fb.run_id, fb.case_id, fb.rating.value, fb.notes, fb.created_at],
            )
            self._conn.commit()

    def get_outputs(self, run_id: str) -> list[RunOutput]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM outputs WHERE run_id=?", [run_id]
            ).fetchall()
        return [
            RunOutput(**{**dict(r), "cached": bool(r["cached"])})
            for r in rows
        ]

    def get_scores(self, run_id: str) -> list[Score]:
        with self._lock:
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
        with self._lock:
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
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(cost_usd), 0) as total FROM outputs WHERE run_id=?",
                [run_id],
            ).fetchone()
        return row["total"]

    def get_scores_for_prompt(self, prompt_hash: str) -> list[Score]:
        with self._lock:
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

    # -- run metadata ----------------------------------------------------------

    def save_run_meta(self, run_id: str, kind: str, prompt_hash: str, model: str,
                      status: str = "running"):
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?)",
                [run_id, kind, prompt_hash, model, status,
                 datetime.now(timezone.utc).isoformat()],
            )
            self._conn.commit()

    def update_run_status(self, run_id: str, status: str):
        with self._lock:
            self._conn.execute(
                "UPDATE runs SET status=? WHERE run_id=?", [status, run_id]
            )
            self._conn.commit()

    def get_run_meta(self, run_id: str) -> Optional[dict]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM runs WHERE run_id=?", [run_id]
            ).fetchone()
        return dict(row) if row else None

    def list_runs(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("""
                SELECT
                    o.run_id,
                    o.prompt_hash,
                    o.model,
                    COUNT(DISTINCT o.case_id) AS case_count,
                    COALESCE(AVG(s.value), 0.0) AS avg_score,
                    COALESCE(SUM(o.cost_usd), 0.0) AS total_cost,
                    SUM(o.cached) AS cached_count,
                    MAX(o.created_at) AS created_at,
                    COALESCE(r.kind, 'eval') AS kind,
                    COALESCE(r.status, 'completed') AS status
                FROM outputs o
                LEFT JOIN scores s ON o.run_id = s.run_id AND o.case_id = s.case_id
                LEFT JOIN runs r ON r.run_id = o.run_id
                GROUP BY o.run_id, o.prompt_hash, o.model
                ORDER BY MAX(o.created_at) DESC
            """).fetchall()
        return [dict(r) for r in rows]

    # -- response cache ---------------------------------------------------------

    def cache_get(self, key: str) -> Optional[tuple[str, int, int]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT output, input_tokens, output_tokens FROM response_cache WHERE key=?",
                [key],
            ).fetchone()
        if row is None:
            return None
        return row["output"], row["input_tokens"], row["output_tokens"]

    def cache_put(self, key: str, model: str, output: str,
                  input_tokens: int, output_tokens: int):
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO response_cache VALUES (?,?,?,?,?,?)",
                [key, model, output, input_tokens, output_tokens,
                 datetime.now(timezone.utc).isoformat()],
            )
            self._conn.commit()

    # -- aggregates -------------------------------------------------------------

    def summary(self) -> dict:
        runs = self.list_runs()
        with self._lock:
            totals = self._conn.execute("""
                SELECT COUNT(*) AS outputs,
                       COALESCE(SUM(cost_usd), 0.0) AS cost,
                       COALESCE(SUM(cached), 0) AS cached,
                       COALESCE(SUM(input_tokens), 0) AS input_tokens,
                       COALESCE(SUM(output_tokens), 0) AS output_tokens
                FROM outputs
            """).fetchone()
        series = [
            {"run_id": r["run_id"], "avg_score": r["avg_score"],
             "created_at": r["created_at"], "kind": r["kind"]}
            for r in reversed(runs)
        ][-30:]
        return {
            "runs": len(runs),
            "outputs": totals["outputs"],
            "total_cost": totals["cost"],
            "cached_responses": totals["cached"],
            "input_tokens": totals["input_tokens"],
            "output_tokens": totals["output_tokens"],
            "latest_avg_score": runs[0]["avg_score"] if runs else None,
            "models": sorted({r["model"] for r in runs}),
            "score_series": series,
        }

    def costs(self) -> dict:
        with self._lock:
            by_model = self._conn.execute("""
                SELECT model,
                       COALESCE(SUM(cost_usd), 0.0) AS cost,
                       COALESCE(SUM(input_tokens), 0) AS input_tokens,
                       COALESCE(SUM(output_tokens), 0) AS output_tokens,
                       COUNT(*) AS calls
                FROM outputs GROUP BY model ORDER BY cost DESC
            """).fetchall()
            by_day = self._conn.execute("""
                SELECT substr(created_at, 1, 10) AS day,
                       COALESCE(SUM(cost_usd), 0.0) AS cost
                FROM outputs GROUP BY day ORDER BY day
            """).fetchall()
        return {
            "by_model": [dict(r) for r in by_model],
            "by_day": [dict(r) for r in by_day],
        }

    def drift_report(self) -> list[dict]:
        """For every drift run, compare its average score to the average of all
        earlier non-drift runs on the same prompt hash and model."""
        runs = self.list_runs()
        report = []
        for run in runs:
            if run["kind"] != "drift":
                continue
            baselines = [
                r for r in runs
                if r["prompt_hash"] == run["prompt_hash"]
                and r["model"] == run["model"]
                and r["kind"] != "drift"
                and r["created_at"] < run["created_at"]
            ]
            baseline_avg = (
                sum(r["avg_score"] for r in baselines) / len(baselines)
                if baselines else None
            )
            report.append({
                "run_id": run["run_id"],
                "prompt_hash": run["prompt_hash"],
                "model": run["model"],
                "created_at": run["created_at"],
                "new_avg": run["avg_score"],
                "baseline_avg": baseline_avg,
                "baseline_runs": len(baselines),
                "delta": (run["avg_score"] - baseline_avg) if baseline_avg is not None else None,
            })
        return report
