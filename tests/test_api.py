from fastapi.testclient import TestClient

from job_agent.api.app import create_app
from tests.conftest import RESUME


def upload(client) -> int:
    r = client.post("/resumes", files={"file": ("resume.md", RESUME.read_bytes())})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_health_open_and_reports_mode(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["demo_mode"] is True


def test_end_to_end_over_http(client):
    rid = upload(client)
    apps = client.post("/search", json={"resume_id": rid, "title": "AI Engineer"}).json()
    assert apps
    aid = apps[0]["id"]
    assert client.post(f"/applications/{aid}/approve").status_code == 422  # nothing to approve
    assert client.post(f"/applications/{aid}/prepare").json()["status"] == "drafted"
    assert client.post(f"/applications/{aid}/applied").status_code == 422  # needs approval
    assert client.post(f"/applications/{aid}/approve").json()["status"] == "approved"
    r = client.patch(f"/applications/{aid}/cover-letter", json={"subject": "s", "body": "new"})
    assert r.json()["status"] == "drafted"
    client.post(f"/applications/{aid}/approve")
    assert (
        client.post(f"/applications/{aid}/applied", json={"note": "via site"}).json()["status"]
        == "applied"
    )
    listed = client.get("/applications", params={"status": "applied"}).json()
    assert [a["id"] for a in listed] == [aid]


def test_validation_and_not_found(client):
    assert client.get("/applications/404").status_code == 404
    bad = client.post("/resumes", files={"file": ("r.exe", b"x" * 500)})
    assert bad.status_code == 422
    assert client.post("/search", json={"resume_id": 1, "title": "x"}).status_code == 422


def test_alerts_crud(client):
    rid = upload(client)
    a = client.post("/alerts", json={"resume_id": rid, "title": "AI Engineer", "min_score": 0})
    assert a.status_code == 201
    assert len(client.get("/alerts").json()) == 1
    assert client.post("/alerts/run").json()["new_matches"]
    assert client.delete(f"/alerts/{a.json()['id']}").status_code == 204
    assert client.delete("/alerts/999").status_code == 404


def test_delete_resume(client):
    rid = upload(client)
    assert client.delete(f"/resumes/{rid}").status_code == 204
    assert client.get("/resumes").json() == []


def test_api_key_enforced(service, settings):
    settings = type(settings).model_validate({**settings.model_dump(), "api_key": "s3cret"})
    c = TestClient(create_app(service, settings))
    assert c.get("/health").status_code == 200
    assert c.get("/resumes").status_code == 401
    assert c.get("/resumes", headers={"X-API-Key": "wrong"}).status_code == 401
    assert c.get("/resumes", headers={"X-API-Key": "s3cret"}).status_code == 200
