from pathlib import Path

from applypilot.schemas import ApplicationCreate, Draft
from applypilot.tracker.sqlite import SQLiteTracker


def test_save_and_read_back(tmp_path: Path) -> None:
    tracker = SQLiteTracker(tmp_path / "tracker.db")
    application = ApplicationCreate(
        posting_source="posting.txt",
        skills=["python", "kubernetes"],
        gaps=["kubernetes"],
        draft=Draft(cover_note="Hello"),
    )
    new_id = tracker.save(application)

    [record] = tracker.recent()
    assert record.id == new_id
    assert record.status == "approved"
    assert record.gaps == ["kubernetes"]
    assert record.draft.cover_note == "Hello"
    assert tracker.get(new_id) == record
    assert tracker.get(new_id + 1) is None
