from datetime import date

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, field_validator

from app.ask_notes.ingest import (
    IngestResult,
    Note,
    NoteFields,
    delete_note,
    fix_fields,
    get_note,
    ingest_note,
)
from app.core.auth_router import CurrentUser
from app.core.env import require_env
from app.core.request_limits import StrictRequest

# One note: save it, read it, correct the fields the model extracted, delete it. app/api.py plugs this router into the one
# FastAPI app. Questions go through the agent, whose askNotes tool runs ask().
router = APIRouter(tags=["ask notes"])


def reject_nul(text: str) -> str:
    """Postgres text can't store the NUL character: reject it with a 422 here, not a 500 later."""
    if "\x00" in text:
        raise ValueError("must not contain the NUL character")
    return text


class NoteRequest(StrictRequest):
    text: str = Field(min_length=1, max_length=20_000, pattern=r"\S")  # at least one non-space character

    @field_validator("text")
    @classmethod
    def no_nul_character(cls, text: str) -> str:
        return reject_nul(text)


class NoteFieldsRequest(StrictRequest):
    """The corrected fields. All five are required (a missing one would clear it); null means unknown."""

    # No length limit here: a longer value the model saved must not block an edit of another field. The route checks
    # NOTE_FIELD_LIMITS on a value that changes. The body is capped as a whole (1 MB).
    injury: str | None
    body_part: str | None
    cause: str | None
    severity: int | None = Field(ge=1, le=10)
    note_date: date | None

    @field_validator("injury", "body_part", "cause")
    @classmethod
    def clean(cls, text: str | None) -> str | None:
        if text is None:
            return None
        reject_nul(text)
        return text.strip() or None  # only spaces = unknown


NOTE_FIELD_LIMITS = {"injury": 200, "body_part": 100, "cause": 200}


@router.post("/notes")
def save_note_endpoint(request: NoteRequest, user: CurrentUser) -> IngestResult:
    """Save a note: extract its fields, chunk it, embed the chunks. Saving it again changes nothing."""
    return ingest_note(request.text, require_env("EMBED_MODEL"), user.id)


@router.get("/notes/{note_id}")
def get_note_endpoint(note_id: int, user: CurrentUser) -> Note:
    """One full note, so the page can show a citation in context and highlight the quote."""
    note = get_note(note_id, user.id)
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    return note


@router.put("/notes/{note_id}/fields")
def fix_fields_endpoint(note_id: int, body: NoteFieldsRequest, request: Request, user: CurrentUser) -> Note:
    """Correct a note's extracted fields. 404 if it isn't yours. A value longer than its limit is refused unless it is
    the value already saved; the answer is 422 with the code `too_long`."""
    values = NoteFields(**body.model_dump())
    stored = get_note(note_id, user.id)
    if stored is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    for name, limit in NOTE_FIELD_LIMITS.items():
        new = getattr(values, name)
        if new is not None and len(new) > limit and new != (getattr(stored, name) or "").strip():
            raise HTTPException(status_code=422, detail={"code": "too_long", "message": f"The {name.replace('_', ' ')} is longer than {limit} characters. Shorten it."})
    note = fix_fields(note_id, values, user.id)
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    request.app.state.forget_chats(user.id)  # or the agent could repeat the old value from an earlier answer
    return note


@router.delete("/notes/{note_id}", status_code=204)
def delete_note_endpoint(note_id: int, request: Request, user: CurrentUser) -> None:
    """Delete a note for good. 404 if it isn't yours."""
    if not delete_note(note_id, user.id):
        raise HTTPException(status_code=404, detail="Note not found.")
    request.app.state.forget_chats(user.id)
