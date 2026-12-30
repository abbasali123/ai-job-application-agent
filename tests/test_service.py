import pytest

from job_agent.errors import NotFoundError, ValidationError
from job_agent.schemas import ApplicationStatus as S
from job_agent.schemas import SearchQuery

Q = SearchQuery(title="AI Engineer")


def test_search_ranks_and_persists(service, resume_id):
    apps = service.search(resume_id, Q)
    scores = [a.match.score for a in apps]
    assert apps and scores == sorted(scores, reverse=True)
    assert all(a.status == S.FOUND for a in apps)
    assert apps[0].events[0].to_status == "found"


def test_search_is_idempotent_and_keeps_status(service, resume_id):
    first = service.search(resume_id, Q)
    service.prepare(first[0].id)
    second = service.search(resume_id, Q)
    assert {a.id for a in first} == {a.id for a in second}
    assert len(service.list_applications()) == len(first)
    assert service.get_application(first[0].id).status == S.DRAFTED


def test_full_human_in_the_loop_flow(service, resume_id):
    app = service.search(resume_id, Q)[0]
    with pytest.raises(ValidationError):  # cannot approve before materials exist
        service.approve(app.id)
    drafted = service.prepare(app.id)
    assert drafted.status == S.DRAFTED and drafted.cover_letter and drafted.suggestions
    with pytest.raises(ValidationError, match="approved"):  # cannot skip approval
        service.mark_applied(app.id)
    assert service.approve(app.id).approved_at is not None
    applied = service.mark_applied(app.id)
    assert applied.status == S.APPLIED and applied.applied_at
    assert [e.to_status for e in applied.events] == ["found", "drafted", "approved", "applied"]
    assert service.transition(app.id, S.INTERVIEW).status == S.INTERVIEW


def test_editing_letter_after_approval_resets_to_drafted(service, resume_id):
    app = service.search(resume_id, Q)[0]
    service.prepare(app.id)
    service.approve(app.id)
    edited = service.update_cover_letter(app.id, "New subject", "Totally new body.")
    assert edited.status == S.DRAFTED and edited.approved_at is None
    with pytest.raises(ValidationError):
        service.update_cover_letter(app.id, "s", "   ")


def test_letter_locked_after_applied(service, resume_id):
    app = service.search(resume_id, Q)[0]
    service.prepare(app.id)
    service.approve(app.id)
    service.mark_applied(app.id)
    with pytest.raises(ValidationError, match="locked"):
        service.update_cover_letter(app.id, "s", "body")


def test_skip_and_restore(service, resume_id):
    app = service.search(resume_id, Q)[0]
    assert service.skip(app.id).status == S.SKIPPED
    assert service.transition(app.id, S.FOUND).status == S.FOUND


def test_filters(service, resume_id):
    apps = service.search(resume_id, Q)
    service.skip(apps[0].id)
    assert [a.id for a in service.list_applications(status=S.SKIPPED)] == [apps[0].id]
    top = apps[1].match.score
    assert all(a.match.score >= top for a in service.list_applications(min_score=top))


def test_missing_entities(service):
    with pytest.raises(NotFoundError):
        service.get_application(999)
    with pytest.raises(NotFoundError):
        service.search(999, Q)


def test_delete_resume_cascades(service, resume_id):
    service.search(resume_id, Q)
    service.create_saved_search(resume_id, Q)
    service.delete_resume(resume_id)
    assert service.list_applications() == [] and service.list_saved_searches() == []
    assert service.list_resumes() == []
