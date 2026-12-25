"""The tracker: applications you approved, and how far each one has come."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel

from applypilot.api.state import StateDep
from applypilot.schemas import ApplicationCreate, ApplicationRecord, Stage

router = APIRouter(prefix="/applications", tags=["applications"])

NOT_FOUND = "There is no such application."


class SavedId(BaseModel):
    id: int


class StageUpdate(BaseModel):
    stage: Stage


@router.post("", status_code=status.HTTP_201_CREATED)
def save_application(body: ApplicationCreate, state: StateDep, reply: Response) -> SavedId:
    """For scripts: save a draft the user has approved. Sending the same one again is safe: it
    isn't stored twice, and you get the first id back with a 200 instead of a 201."""
    receipt = state.tracker.save(body, "approved")
    if not receipt.is_new:
        reply.status_code = status.HTTP_200_OK
    return SavedId(id=receipt.id)


@router.get("")
def list_applications(
    state: StateDep, limit: Annotated[int, Query(ge=1, le=500)] = 50
) -> list[ApplicationRecord]:
    return state.tracker.recent(limit)


@router.get("/{application_id}")
def get_application(application_id: int, state: StateDep) -> ApplicationRecord:
    record = state.tracker.get(application_id)
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return record


@router.patch("/{application_id}")
def set_stage(application_id: int, body: StageUpdate, state: StateDep) -> ApplicationRecord:
    record = state.tracker.set_stage(application_id, body.stage)
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return record


@router.delete("/{application_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_application(application_id: int, state: StateDep) -> None:
    if not state.tracker.delete(application_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    state.runs.store.forget_application(application_id)
