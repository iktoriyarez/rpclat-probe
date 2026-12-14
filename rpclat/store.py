"""SQLite persistence for probe runs."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    label TEXT NOT NULL,
    url TEXT NOT NULL,
    ok INTEGER NOT NULL,
    samples INTEGER NOT NULL,
    median_ms REAL,
    p95_ms REAL,
    block_number INTEGER,
    error TEXT
);
CREATE INDEX IF NOT EXISTS runs_started_at ON runs (started_at);
"""


def connect(path: Path) -> sqlite3.Connection:
    """Open the store and create the schema when it is missing."""
    path = Path(path)
    if not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    return connection


def record_run(connection, started_at: str, result) -> int:
    """Insert one probe result and return its row id."""
    cursor = connection.execute(
        "INSERT INTO runs (started_at, label, url, ok, samples, median_ms,"
        " p95_ms, block_number, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            started_at,
            result.endpoint.label,
            result.endpoint.url,
            int(result.ok),
            len(result.latencies_ms),
            result.median_ms,
            result.p95_ms,
            result.block_number,
            result.error,
        ),
    )
    connection.commit()
    return int(cursor.lastrowid)


def recent_runs(connection, limit: int = 20) -> list[sqlite3.Row]:
    """Newest runs first, capped at the given limit."""
    return list(connection.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)))


def latest_by_label(connection) -> list[sqlite3.Row]:
    """One row per endpoint label, the most recent run of each."""
    return list(
        connection.execute(
            "SELECT r.* FROM runs AS r JOIN"
            " (SELECT label, MAX(id) AS newest FROM runs GROUP BY label) AS last"
            " ON r.id = last.newest ORDER BY r.label"
        )
    )
