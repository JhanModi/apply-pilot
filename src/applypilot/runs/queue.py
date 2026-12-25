"""Does runs one at a time, in the background.

A run takes a minute or two on a laptop, too long to hold a web request open. One at a time,
because two runs would fight over the same GPU and both would be slower than in turn.
"""

import logging
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Lock
from typing import Any

from applypilot.errors import ApplyPilotError, TrackerError
from applypilot.interfaces import Orchestrator
from applypilot.observability.tracing import SpanRecord, watch_spans
from applypilot.runs.store import NewRun, Run, RunStep, RunStore, RunSummary
from applypilot.schemas import RunResult

logger = logging.getLogger(__name__)

RESTARTED = "ApplyPilot was closed before this run finished. Start it again."
UNEXPECTED = "Something went wrong that ApplyPilot doesn't know about. The details are in its log."
ACTIVE = ("queued", "running")


class RunCancelledError(Exception):
    """You stopped the run. Raised between two steps or model calls."""


class RunQueue:
    def __init__(self, store: RunStore, orchestrator_for: Callable[[str], Orchestrator]) -> None:
        self.store = store
        self._orchestrator_for = orchestrator_for
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="run")
        # Progress changes several times a second, so it lives here and is stored at the end.
        self._active: dict[int, Run] = {}
        self._futures: dict[int, Future[None]] = {}
        self._cancelled: set[int] = set()
        self._lock = Lock()
        for old in store.recent(limit=-1):
            if old.state in ACTIVE and (run := store.get(old.id)):
                store.update(_ended(run, "failed", error=RESTARTED))

    def start(self, new: NewRun) -> Run:
        run = self.store.add(new)
        with self._lock:
            self._active[run.id] = run
            self._futures[run.id] = self._pool.submit(self._do, run.id)
        return run

    def get(self, run_id: int) -> Run | None:
        with self._lock:
            active = self._active.get(run_id)
        return active or self.store.get(run_id)

    def recent(self, limit: int = 100) -> list[RunSummary]:
        with self._lock:
            active = {run.id: run.summary() for run in self._active.values()}
        return [active.get(run.id, run) for run in self.store.recent(limit)]

    def cancel(self, run_id: int) -> Run | None:
        """A waiting run is dropped at once. A running one stops after the current model call."""
        with self._lock:
            future = self._futures.get(run_id)
            if future is None:
                return self.store.get(run_id)
            self._cancelled.add(run_id)
            dropped = future.cancel()
        if dropped:
            self._finish(run_id, "cancelled")
        return self.get(run_id)

    def close(self) -> None:
        """Stop the current run at its next step and drop the waiting ones."""
        with self._lock:
            self._cancelled.update(self._active)
        self._pool.shutdown(wait=True, cancel_futures=True)

    def _do(self, run_id: int) -> None:
        try:
            self._change(run_id, state="running", started_at=datetime.now(UTC))
            with watch_spans(lambda span, ended: self._progress(run_id, span, ended)):
                run = self._active[run_id]
                self._stop_if_cancelled(run_id)
                result = self._orchestrator_for(run.setup).run(run.source, approver=None)
        except RunCancelledError:
            self._finish(run_id, "cancelled")
        except (ApplyPilotError, FileNotFoundError, PermissionError, ValueError) as exc:
            self._finish(run_id, "failed", error=str(exc))
        except Exception:  # a bug: say so in the app instead of leaving the run hanging
            logger.exception("Run %d failed", run_id)
            self._finish(run_id, "failed", error=UNEXPECTED)
        else:
            self._finish(run_id, "done", result=result, **_counts(result))

    def _progress(self, run_id: int, span: SpanRecord, ended: bool) -> None:
        with self._lock:
            run = self._active[run_id]
            steps = list(run.steps)
            going_on = bool(steps) and not steps[-1].done
            started_at = steps.pop().started_at if going_on else datetime.now(UTC)
            steps.append(RunStep(**span.model_dump(), started_at=started_at, done=ended))
            self._active[run_id] = run.model_copy(update={"steps": steps})
        if not ended:
            self._stop_if_cancelled(run_id)

    def _stop_if_cancelled(self, run_id: int) -> None:
        if run_id in self._cancelled:
            raise RunCancelledError

    def _change(self, run_id: int, **changes: Any) -> None:
        with self._lock:
            self._active[run_id] = self._active[run_id].model_copy(update=changes)

    def _finish(self, run_id: int, state: str, **changes: Any) -> None:
        with self._lock:
            run = _ended(self._active[run_id], state, **changes)
            self._active[run_id] = run
        try:
            self.store.update(run)
        except TrackerError:
            return  # keep it in memory, so the draft isn't lost while the app is open
        with self._lock:
            del self._active[run_id]
            self._futures.pop(run_id, None)
            self._cancelled.discard(run_id)


def _ended(run: Run, state: str, **changes: Any) -> Run:
    result: RunResult | None = changes.get("result")
    if result is not None and result.title:
        changes["title"] = result.title
    return run.model_copy(update={"state": state, "finished_at": datetime.now(UTC), **changes})


def _counts(result: RunResult) -> dict[str, int]:
    unproven = len(result.report.indirect_skills())
    return {
        "shown": len(result.report.covered_skills()) - unproven,
        "unproven": unproven,
        "missing": len(result.report.gap_skills()),
    }
