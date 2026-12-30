import pytest

from job_agent.errors import ValidationError
from job_agent.schemas import ApplicationStatus as S
from job_agent.workflow import TRANSITIONS, check_transition


def test_applied_only_from_approved():
    for s in S:
        if s == S.APPROVED:
            check_transition(s, S.APPLIED)
        else:
            with pytest.raises(ValidationError):
                check_transition(s, S.APPLIED)


def test_approval_needs_cover_letter():
    with pytest.raises(ValidationError, match="cover letter"):
        check_transition(S.DRAFTED, S.APPROVED, cover_letter="  ")
    check_transition(S.DRAFTED, S.APPROVED, cover_letter="Dear team")


def test_closed_is_terminal_and_every_status_covered():
    assert not TRANSITIONS[S.CLOSED]
    assert set(TRANSITIONS) == set(S)
