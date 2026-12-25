"""Your resume and notes: what is there, what was read from it, adding and removing files."""

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel

from applypilot.api.state import StateDep
from applypilot.errors import ProfileError
from applypilot.rag.profile import (
    MAX_FILE_BYTES,
    ProfileFile,
    add_profile_file,
    describe_profile,
    remove_profile_file,
)

router = APIRouter(prefix="/profile", tags=["profile"])


class Profile(BaseModel):
    folder: str
    files: list[ProfileFile]


@router.get("")
def get_profile(state: StateDep) -> Profile:
    folder = state.settings.profile_dir
    return Profile(folder=str(folder), files=describe_profile(folder))


@router.put("/files/{name}")
async def add_file(name: str, request: Request, state: StateDep) -> Profile:
    """The body is the file itself. It is kept only if text can be read from it."""
    content = bytearray()
    async for part in request.stream():
        content += part
        if len(content) > MAX_FILE_BYTES:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE,
                f"The file is larger than {MAX_FILE_BYTES // 1_000_000} MB.",
            )
    try:
        add_profile_file(state.settings.profile_dir, name, bytes(content))
    except ProfileError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    state.workshop.start_over()
    return get_profile(state)


@router.delete("/files/{name:path}")
def remove_file(name: str, state: StateDep) -> Profile:
    if not remove_profile_file(state.settings.profile_dir, name):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There is no such file of yours.")
    state.workshop.start_over()
    return get_profile(state)
