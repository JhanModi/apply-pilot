import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from applypilot.errors import TrackerError
from applypilot.schemas import ApplicationCreate, Draft
from applypilot.tracker.sqlite import SQLiteTracker


def application(cover_note: str = "Hello", source: str = "posting.txt") -> ApplicationCreate:
    return ApplicationCreate(
        posting_source=source,
        skills=["python", "kubernetes"],
        gaps=["kubernetes"],
        draft=Draft(cover_note=cover_note),
    )


def test_save_and_read_back(tmp_path: Path) -> None:
    tracker = SQLiteTracker(tmp_path / "tracker.db")
    receipt = tracker.save(application())
    new_id = receipt.id
    assert receipt.is_new

    [record] = tracker.recent()
    assert record.id == new_id
    assert record.status == "approved"
    assert record.gaps == ["kubernetes"]
    assert record.draft.cover_note == "Hello"
    assert tracker.get(new_id) == record
    assert tracker.get(new_id + 1) is None


def test_saving_the_same_application_again_adds_nothing(tmp_path: Path) -> None:
    tracker = SQLiteTracker(tmp_path / "tracker.db")
    first = tracker.save(application())
    again = tracker.save(application())
    assert (again.id, again.is_new) == (first.id, False)
    assert len(tracker.recent()) == 1


def test_a_new_draft_or_another_posting_is_a_new_application(tmp_path: Path) -> None:
    tracker = SQLiteTracker(tmp_path / "tracker.db")
    tracker.save(application())
    newer = tracker.save(application("A better note"))
    tracker.save(application(source="other.txt"))
    assert len(tracker.recent()) == 3

    latest = tracker.latest_for("posting.txt")
    assert latest is not None
    assert latest.id == newer.id
    assert tracker.latest_for("never-saved.txt") is None


def test_saves_at_the_same_moment_store_one_copy(tmp_path: Path) -> None:
    tracker = SQLiteTracker(tmp_path / "tracker.db")
    with ThreadPoolExecutor(8) as pool:
        receipts = list(pool.map(lambda _: tracker.save(application()), range(24)))
    assert sum(r.is_new for r in receipts) == 1
    assert len({r.id for r in receipts}) == 1
    assert len(tracker.recent()) == 1


def test_database_trouble_is_one_readable_error(tmp_path: Path) -> None:
    broken = tmp_path / "broken.db"
    broken.write_text("this is not a database, but it is long enough to look at" * 20)
    with pytest.raises(TrackerError, match="can't be used"):
        SQLiteTracker(broken)

    tracker = SQLiteTracker(tmp_path / "tracker.db")
    with sqlite3.connect(tracker.db_path) as conn:
        conn.execute("DROP TABLE applications")
    conn.close()
    with pytest.raises(TrackerError, match="no such table"):
        tracker.save(application())


def test_a_database_from_before_stages_existed_still_works(tmp_path: Path) -> None:
    tracker = SQLiteTracker(tmp_path / "tracker.db")
    old = tracker.save(application()).id
    with sqlite3.connect(tracker.db_path) as conn:
        conn.execute("DROP TABLE stage_changes")
        # Saved before applications had a title.
        conn.execute("UPDATE applications SET payload = json_remove(payload, '$.title')")
    conn.close()

    tracker = SQLiteTracker(tracker.db_path)
    record = tracker.get(old)
    assert record is not None
    assert (record.stage, record.title) == ("saved", "")
    moved = tracker.set_stage(old, "applied")
    assert moved is not None
    assert [change.stage for change in moved.history] == ["saved", "applied"]
    assert moved.history[0].at == record.created_at


def test_deleting_an_application_deletes_only_that_one(tmp_path: Path) -> None:
    tracker = SQLiteTracker(tmp_path / "tracker.db")
    first, second = tracker.save(application()).id, tracker.save(application("Other")).id
    tracker.set_stage(first, "applied")
    tracker.set_stage(second, "offer")
    assert tracker.delete(first)
    assert not tracker.delete(first)
    [left] = tracker.recent()
    assert (left.id, left.stage) == (second, "offer")
    assert tracker.set_stage(first, "applied") is None
