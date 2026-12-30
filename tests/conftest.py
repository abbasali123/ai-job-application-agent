from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from job_agent.api.app import create_app
from job_agent.config import Settings
from job_agent.demo import DemoLLM
from job_agent.service import JobAgentService
from job_agent.sources.sample import SampleJobSource

ROOT = Path(__file__).resolve().parents[1]
RESUME = ROOT / "data" / "sample" / "sample_resume.md"


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch):
    for key in ("API_KEY", "DEMO_MODE", "DATABASE_URL", "ALERT_WEBHOOK_URL"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        demo_mode=True,
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
    )


@pytest.fixture
def service(settings) -> JobAgentService:
    return JobAgentService(settings, DemoLLM(), SampleJobSource())


@pytest.fixture
def resume_id(service) -> int:
    return service.add_resume("resume.md", RESUME.read_bytes()).id


@pytest.fixture
def client(service) -> TestClient:
    return TestClient(create_app(service, service.settings))
