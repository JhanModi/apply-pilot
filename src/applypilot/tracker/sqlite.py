"""SQLite-backed tracker: one local file, built into Python, $0."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from applypilot.schemas import ApplicationCreate, ApplicationRecord, ApplicationStatus

SCHEMA = """
CREATE TABLE IF NOT EXISTS applications (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at     TEXT NOT NULL,
    status         TEXT NOT NULL,
    posting_source TEXT NOT NULL,
    payload        TEXT NOT NULL
)
"""


class SQLiteTracker:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # Open, commit, and always close: an open handle locks the file on Windows.
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def save(self, application: ApplicationCreate, status: ApplicationStatus = "approved") -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO applications (created_at, status, posting_source, payload) "
                "VALUES (?, ?, ?, ?)",
                (
                    datetime.now(UTC).isoformat(),
                    status,
                    application.posting_source,
                    application.model_dump_json(),
                ),
            )
            if cursor.lastrowid is None:
                raise RuntimeError("Insert into the tracker returned no row id")
            return cursor.lastrowid

    def recent(self, limit: int = 50) -> list[ApplicationRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, created_at, status, payload FROM applications ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [_to_record(*row) for row in rows]

    def get(self, application_id: int) -> ApplicationRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, created_at, status, payload FROM applications WHERE id = ?",
                (application_id,),
            ).fetchone()
        return _to_record(*row) if row else None


def _to_record(row_id: int, created_at: str, status: str, payload: str) -> ApplicationRecord:
    return ApplicationRecord.model_validate(
        {**json.loads(payload), "id": row_id, "created_at": created_at, "status": status}
    )
