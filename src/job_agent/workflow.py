"""Application status state machine (human-in-the-loop rules live here, not in prompts)."""

from __future__ import annotations

from job_agent.errors import ValidationError
from job_agent.schemas import ApplicationStatus as S

TRANSITIONS: dict[S, frozenset[S]] = {
    S.FOUND: frozenset({S.DRAFTED, S.SKIPPED}),
    S.DRAFTED: frozenset({S.APPROVED, S.DRAFTED, S.SKIPPED}),
    S.APPROVED: frozenset({S.APPLIED, S.DRAFTED, S.SKIPPED}),
    S.APPLIED: frozenset({S.INTERVIEW, S.CLOSED}),
    S.INTERVIEW: frozenset({S.OFFER, S.CLOSED}),
    S.OFFER: frozenset({S.CLOSED}),
    S.SKIPPED: frozenset({S.FOUND}),
    S.CLOSED: frozenset(),
}


def check_transition(current: S, target: S, *, cover_letter: str = "") -> None:
    if target not in TRANSITIONS[current]:
        raise ValidationError(
            f"Cannot move an application from '{current.value}' to '{target.value}'."
            + (" It must be approved by a human first." if target == S.APPLIED else "")
        )
    if target == S.APPROVED and not cover_letter.strip():
        raise ValidationError("Cannot approve an application without a cover letter.")
