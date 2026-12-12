from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS experiments (
    id TEXT PRIMARY KEY,
    name TEXT,
    status TEXT,
    created_at TEXT,
    manifest_path TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    experiment_id TEXT NOT NULL,
    id TEXT NOT NULL,
    plan_index INTEGER,
    task_id TEXT,
    variant_name TEXT,
    repeat_index INTEGER,
    status TEXT,
    model TEXT,
    agent_version TEXT,
    duration_seconds REAL,
    agent_duration_seconds REAL,
    setup_duration_seconds REAL,
    evaluation_duration_seconds REAL,
    total_tokens INTEGER,
    tokens_json TEXT,
    cost_usd REAL,
    cost_source TEXT,
    error_message TEXT,
    started_at TEXT,
    finished_at TEXT,
    run_dir TEXT,
    PRIMARY KEY (experiment_id, id)
);
CREATE INDEX IF NOT EXISTS idx_runs_experiment ON runs(experiment_id);
"""


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class Repository:
    """SQLite result store (TZ §18). One locked connection, WAL mode, atomic upserts."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript("PRAGMA journal_mode=WAL;")
            self._conn.executescript(_SCHEMA)
            self._conn.execute(
                "INSERT OR REPLACE INTO schema_meta(key,value) VALUES('schema_version',?)",
                (str(SCHEMA_VERSION),),
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # experiments ---------------------------------------------------------
    def create_experiment(self, exp_id: str, name: str, manifest_path: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO experiments(id,name,status,created_at,manifest_path) VALUES(?,?,?,?,?)",
                (exp_id, name, "running", utc_now(), manifest_path),
            )
            self._conn.commit()

    def set_experiment_status(self, exp_id: str, status: str) -> None:
        with self._lock:
            self._conn.execute("UPDATE experiments SET status=? WHERE id=?", (status, exp_id))
            self._conn.commit()

    def get_experiment(self, exp_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM experiments WHERE id=?", (exp_id,)).fetchone()
        return dict(row) if row else None

    def list_experiments(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM experiments ORDER BY created_at DESC, id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_experiment(self, exp_id: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM runs WHERE experiment_id=?", (exp_id,))
            self._conn.execute("DELETE FROM experiments WHERE id=?", (exp_id,))
            self._conn.commit()

    # runs ----------------------------------------------------------------
    _RUN_COLS = (
        "experiment_id",
        "id",
        "plan_index",
        "task_id",
        "variant_name",
        "repeat_index",
        "status",
        "model",
        "agent_version",
        "duration_seconds",
        "agent_duration_seconds",
        "setup_duration_seconds",
        "evaluation_duration_seconds",
        "total_tokens",
        "tokens_json",
        "cost_usd",
        "cost_source",
        "error_message",
        "started_at",
        "finished_at",
        "run_dir",
    )

    def upsert_run(self, run: dict) -> None:
        run = dict(run)
        run["tokens_json"] = (
            json.dumps(run.get("tokens")) if run.get("tokens") is not None else None
        )
        cols = [c for c in self._RUN_COLS]
        placeholders = ",".join("?" for _ in cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c not in ("experiment_id", "id"))
        sql = (
            f"INSERT INTO runs({','.join(cols)}) VALUES({placeholders}) "
            f"ON CONFLICT(experiment_id,id) DO UPDATE SET {updates}"
        )
        with self._lock:
            self._conn.execute(sql, [run.get(c) for c in cols])
            self._conn.commit()

    def update_run_status(self, run_id: str, status: str) -> None:
        with self._lock:
            self._conn.execute("UPDATE runs SET status=? WHERE id=?", (status, run_id))
            self._conn.commit()

    def get_run(self, experiment_id: str, run_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM runs WHERE experiment_id=? AND id=?", (experiment_id, run_id)
            ).fetchone()
        return self._row_to_run(row) if row else None

    def get_runs(self, experiment_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM runs WHERE experiment_id=? ORDER BY plan_index, id",
                (experiment_id,),
            ).fetchall()
        return [self._row_to_run(r) for r in rows]

    @staticmethod
    def _row_to_run(row) -> dict:
        d = dict(row)
        d["tokens"] = json.loads(d.pop("tokens_json")) if d.get("tokens_json") else None
        return d
