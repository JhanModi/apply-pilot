"""Where runs are kept, so a draft survives a closed tab or a restart."""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from applypilot.errors import TrackerError
from applypilot.observability.tracing import SpanRecord
from applypilot.schemas import RunResult

logger = logging.getLogger(__name__)

RunKind = Literal["application", "comparison"]
RunState = Literal["queued", "running", "done", "failed", "cancelled"]


class NewRun(BaseModel):
    source: str  # what the orchestrator gets: a URL or a saved file
    title: str
    setup: str
    kind: RunKind = "application"
    group: str | None = None  # the runs of one comparison share it


class RunStep(SpanRecord):
    started_at: datetime
    done: bool = False


class RunSummary(NewRun):
    """A run without its result, for lists."""

    id: int
    created_at: datetime
    state: RunState = "queued"
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None
    application_id: int | None = None  # set once you approved the draft
    shown: int | None = None  # skills your profile shows, and names
    unproven: int | None = None  # skills it shows without naming them
    missing: int | None = None


class Run(RunSummary):
    steps: list[RunStep] = Field(default_factory=list)
    result: RunResult | None = None

    def summary(self) -> RunSummary:
        return RunSummary.model_validate(self.model_dump(exclude={"steps", "result"}))


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    summary TEXT NOT NULL,
    payload TEXT NOT NULL
)
"""


class RunStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        with self._connect() as conn:
            conn.execute(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.db_path)
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()
        except (sqlite3.Error, OSError) as exc:
            logger.warning("Runs %s: %s", self.db_path, exc)
            raise TrackerError(f"The database can't be used right now: {exc}.") from exc

    def add(self, new: NewRun) -> Run:
        with self._connect() as conn:
            cursor = conn.execute("INSERT INTO runs (summary, payload) VALUES ('', '')")
            if cursor.lastrowid is None:
                raise RuntimeError("Insert into runs returned no row id")
            run = Run(id=cursor.lastrowid, created_at=datetime.now(UTC), **new.model_dump())
            _write(conn, run)
            return run

    def update(self, run: Run) -> None:
        with self._connect() as conn:
            _write(conn, run)

    def get(self, run_id: int) -> Run | None:
        with self._connect() as conn:
            row = conn.execute("SELECT payload FROM runs WHERE id = ?", (run_id,)).fetchone()
        return Run.model_validate_json(row[0]) if row else None

    def recent(self, limit: int = 100) -> list[RunSummary]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT summary FROM runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [RunSummary.model_validate_json(row[0]) for row in rows]

    def delete(self, run_id: int) -> bool:
        with self._connect() as conn:
            return conn.execute("DELETE FROM runs WHERE id = ?", (run_id,)).rowcount > 0

    def forget_application(self, application_id: int) -> None:
        """The application was deleted, so its draft can be saved again."""
        for summary in self.recent(limit=-1):  # -1: no limit
            if summary.application_id == application_id and (run := self.get(summary.id)):
                self.update(run.model_copy(update={"application_id": None}))


def _write(conn: sqlite3.Connection, run: Run) -> None:
    conn.execute(
        "UPDATE runs SET summary = ?, payload = ? WHERE id = ?",
        (run.summary().model_dump_json(), run.model_dump_json(), run.id),
    )
