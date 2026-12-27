"""SQLite-backed tracker: one local file, built into Python, $0."""

import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from applypilot.errors import TrackerError
from applypilot.schemas import (
    ApplicationCreate,
    ApplicationRecord,
    ApplicationStatus,
    SaveReceipt,
    Stage,
    StageChange,
)

logger = logging.getLogger(__name__)

APPLICATIONS = """
CREATE TABLE IF NOT EXISTS applications (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at     TEXT NOT NULL,
    status         TEXT NOT NULL,
    posting_source TEXT NOT NULL,
    payload        TEXT NOT NULL
)
"""
# A table of its own, so a database from before stages existed needs no change: an
# application without rows here is simply still "saved".
STAGE_CHANGES = """
CREATE TABLE IF NOT EXISTS stage_changes (
    application_id INTEGER NOT NULL REFERENCES applications (id),
    stage          TEXT NOT NULL,
    at             TEXT NOT NULL
)
"""
SELECT = "SELECT id, created_at, status, payload FROM applications"


class SQLiteTracker:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        try:
            db_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise TrackerError(f"The tracker's folder can't be created: {exc}") from exc
        with self._connect() as conn:
            conn.execute(APPLICATIONS)
            conn.execute(STAGE_CHANGES)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # Open, commit, and always close: an open handle locks the file on Windows.
        try:
            conn = sqlite3.connect(self.db_path)
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()
        except sqlite3.Error as exc:  # locked by another program, disk full, not a database...
            logger.warning("Tracker %s: %s", self.db_path, exc)
            raise TrackerError(f"The tracker database can't be used right now: {exc}.") from exc

    def save(
        self, application: ApplicationCreate, status: ApplicationStatus = "approved"
    ) -> SaveReceipt:
        """A double click, or a client that repeats a call because the answer got lost, must
        not store the same thing twice. A new draft for the same posting is a new row."""
        payload = application.model_dump_json()
        with self._connect() as conn:
            # Take the write lock before looking, or two saves at once could both see nothing.
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT id FROM applications WHERE posting_source = ? AND status = ? "
                "AND payload = ?",
                (application.posting_source, status, payload),
            ).fetchone()
            if row:
                return SaveReceipt(id=row[0], is_new=False)
            cursor = conn.execute(
                "INSERT INTO applications (created_at, status, posting_source, payload) "
                "VALUES (?, ?, ?, ?)",
                (
                    datetime.now(UTC).isoformat(),
                    status,
                    application.posting_source,
                    payload,
                ),
            )
            if cursor.lastrowid is None:
                raise RuntimeError("Insert into the tracker returned no row id")
            return SaveReceipt(id=cursor.lastrowid, is_new=True)

    def recent(self, limit: int = 50) -> list[ApplicationRecord]:
        with self._connect() as conn:
            rows = conn.execute(f"{SELECT} ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [_to_record(conn, *row) for row in rows]

    def get(self, application_id: int) -> ApplicationRecord | None:
        with self._connect() as conn:
            row = conn.execute(f"{SELECT} WHERE id = ?", (application_id,)).fetchone()
            return _to_record(conn, *row) if row else None

    def latest_for(self, posting_source: str) -> ApplicationRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                f"{SELECT} WHERE posting_source = ? ORDER BY id DESC LIMIT 1", (posting_source,)
            ).fetchone()
            return _to_record(conn, *row) if row else None

    def set_stage(self, application_id: int, stage: Stage) -> ApplicationRecord | None:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")  # look and write as one step, like save()
            row = conn.execute(f"{SELECT} WHERE id = ?", (application_id,)).fetchone()
            if row is None:
                return None
            if _to_record(conn, *row).stage != stage:
                conn.execute(
                    "INSERT INTO stage_changes (application_id, stage, at) VALUES (?, ?, ?)",
                    (application_id, stage, datetime.now(UTC).isoformat()),
                )
            return _to_record(conn, *row)

    def delete(self, application_id: int) -> bool:
        with self._connect() as conn:
            conn.execute("DELETE FROM stage_changes WHERE application_id = ?", (application_id,))
            deleted = conn.execute("DELETE FROM applications WHERE id = ?", (application_id,))
            return deleted.rowcount > 0


def _to_record(
    conn: sqlite3.Connection, row_id: int, created_at: str, status: str, payload: str
) -> ApplicationRecord:
    changes = conn.execute(
        "SELECT stage, at FROM stage_changes WHERE application_id = ? ORDER BY rowid", (row_id,)
    ).fetchall()
    history = [
        StageChange.model_validate({"stage": stage, "at": at})
        for stage, at in [("saved", created_at), *changes]
    ]
    return ApplicationRecord.model_validate(
        {
            **json.loads(payload),
            "id": row_id,
            "created_at": created_at,
            "status": status,
            "stage": history[-1].stage,
            "history": history,
        }
    )
