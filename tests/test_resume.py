import pytest

from job_agent.demo import DemoLLM
from job_agent.errors import ValidationError
from job_agent.resume import extract_resume_text, parse_resume
from tests.conftest import RESUME


def test_parse_sample_resume(settings):
    text = extract_resume_text("r.md", RESUME.read_bytes(), settings)
    p = parse_resume(DemoLLM(), text)
    assert p.name == "Jordan Rivera"
    assert p.email == "jordan.rivera@example.com"
    assert "Python" in p.skills and p.years_experience == 4
    assert p.experience and p.experience[0].company.startswith("Northwind")


def test_rejects_unsupported_type(settings):
    with pytest.raises(ValidationError, match="Unsupported"):
        extract_resume_text("r.exe", b"x" * 500, settings)


def test_rejects_too_large(settings):
    with pytest.raises(ValidationError, match="limit"):
        extract_resume_text("r.txt", b"x" * (settings.max_resume_mb * 1024 * 1024 + 1), settings)


def test_rejects_empty_and_bad_pdf(settings):
    with pytest.raises(ValidationError, match="readable"):
        extract_resume_text("r.txt", b"too short", settings)
    with pytest.raises(ValidationError, match="PDF"):
        extract_resume_text("r.pdf", b"%PDF-1.4 garbage", settings)
