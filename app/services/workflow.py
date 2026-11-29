from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import ExceptionEvent, ReconException, utcnow

OPEN_STATES = ("OPEN", "IN_REVIEW")
TERMINAL_STATES = ("RESOLVED", "WAIVED")
TRANSITIONS: dict[str, set[str]] = {
    "OPEN": {"IN_REVIEW", "RESOLVED", "WAIVED"},
    "IN_REVIEW": {"OPEN", "RESOLVED", "WAIVED"},
    "RESOLVED": set(),
    "WAIVED": set(),
}


class InvalidTransition(Exception):
    pass


def apply_transition(db: Session, ex: ReconException, to_status: str, actor: str, note: str | None = None) -> None:
    if to_status not in TRANSITIONS.get(ex.status, set()):
        raise InvalidTransition(f"{ex.status} -> {to_status} is not allowed")
    if to_status in TERMINAL_STATES and not (note and note.strip()):
        raise ValueError("A note is required to resolve or waive an exception")
    db.add(ExceptionEvent(exception_id=ex.id, from_status=ex.status, to_status=to_status,
                          actor=actor, note=note))
    ex.status = to_status
    if to_status in TERMINAL_STATES:
        ex.resolved_at = utcnow()
        ex.resolution_note = note
