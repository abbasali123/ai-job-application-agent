import httpx

from job_agent.schemas import SearchQuery

Q = SearchQuery(title="AI Engineer")


def test_alert_returns_only_new_jobs(service, resume_id):
    service.create_saved_search(resume_id, Q, min_score=0)
    first = service.run_alerts()
    assert first.searches_run == 1 and first.new_matches
    second = service.run_alerts()
    assert second.new_matches == []
    assert service.list_saved_searches()[0].last_run_at is not None


def test_alert_min_score_filters(service, resume_id):
    service.create_saved_search(resume_id, Q, min_score=100)
    res = service.run_alerts()
    assert all(a.match.score == 100 for a in res.new_matches)


def test_alert_skips_already_tracked_jobs(service, resume_id):
    service.search(resume_id, Q)
    service.create_saved_search(resume_id, Q, min_score=0)
    assert service.run_alerts().new_matches == []


def test_webhook_called_with_summary(service, resume_id, monkeypatch):
    sent = {}

    def fake_post(url, json, timeout):
        sent.update(url=url, json=json)
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    service.settings.alert_webhook_url = "https://hooks.example.com/x"
    service.create_saved_search(resume_id, Q, min_score=0)
    service.run_alerts()
    assert sent["url"] == "https://hooks.example.com/x"
    assert "new job match" in sent["json"]["text"]


def test_webhook_failure_does_not_break_alerts(service, resume_id, monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "post", boom)
    service.settings.alert_webhook_url = "https://hooks.example.com/x"
    service.create_saved_search(resume_id, Q, min_score=0)
    assert service.run_alerts().new_matches
