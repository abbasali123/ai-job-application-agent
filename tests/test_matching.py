from job_agent.demo import DemoLLM
from job_agent.matching import assess_job, compute_score
from job_agent.resume import parse_resume
from job_agent.schemas import JobPosting
from tests.conftest import RESUME


def test_compute_score_blend():
    assert compute_score(100, 100, 100, True) == 100
    assert compute_score(0, 0, 0, True) == 0
    assert compute_score(100, 0, 0, True) == 55
    # no required skills listed -> coverage falls back to LLM fit
    assert compute_score(0, 80, 0, False) == round(0.55 * 80 + 0.35 * 80)


def _job(**kw) -> JobPosting:
    base = dict(url="https://x.example/1", title="AI Engineer", company="Acme", seniority="Mid")
    return JobPosting(**{**base, **kw})


def test_assess_reports_missing_and_never_trusts_llm_for_skills():
    text = RESUME.read_text()
    llm = DemoLLM()
    profile = parse_resume(llm, text)
    m = assess_job(llm, profile, text, _job(required_skills=["Python", "Rust", "FastAPI"]))
    assert set(m.matched_skills) == {"Python", "FastAPI"}
    assert m.missing_skills == ["Rust"]
    assert m.skill_coverage == 67
    assert 0 <= m.score <= 100


def test_seniority_gap_lowers_fit():
    text = RESUME.read_text()
    llm = DemoLLM()
    profile = parse_resume(llm, text)
    mid = assess_job(llm, profile, text, _job(seniority="Mid"))
    staff = assess_job(llm, profile, text, _job(seniority="Staff"))
    assert staff.fit < mid.fit
