"""Job/resume matching: deterministic skill coverage + LLM experience-fit, blended in code.

score = 0.55 * required-skill coverage + 0.35 * experience fit + 0.10 * nice-to-have coverage
(if a posting lists no required skills, coverage falls back to the LLM fit score).
"""

from __future__ import annotations

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from job_agent.prompts import FIT_SYSTEM
from job_agent.schemas import FitAssessment, JobPosting, MatchResult, ResumeProfile
from job_agent.skills import match_skills

W_SKILLS, W_FIT, W_NICE = 0.55, 0.35, 0.10
JOB_CHARS = 5000
RESUME_CHARS = 6000


def format_job(job: JobPosting) -> str:
    return (
        f"Title: {job.title}\nCompany: {job.company}\nLocation: {job.location or 'n/a'}\n"
        f"Seniority: {job.seniority or 'n/a'}\n"
        f"Required skills: {', '.join(job.required_skills) or 'n/a'}\n"
        f"Nice to have: {', '.join(job.nice_to_have_skills) or 'n/a'}\n"
        f"Description: {job.description[:JOB_CHARS]}"
    )


def format_resume(profile: ResumeProfile, text: str) -> str:
    return f"{profile.model_dump_json()}\n\nFull text:\n{text[:RESUME_CHARS]}"


def compute_score(coverage: float, fit: float, nice_coverage: float, has_required: bool) -> int:
    coverage = coverage if has_required else fit
    return max(0, min(100, round(W_SKILLS * coverage + W_FIT * fit + W_NICE * nice_coverage)))


def assess_job(
    llm: BaseChatModel, profile: ResumeProfile, resume_text: str, job: JobPosting
) -> MatchResult:
    matched, missing = match_skills(job.required_skills, profile.skills, resume_text)
    nice_matched, nice_missing = match_skills(job.nice_to_have_skills, profile.skills, resume_text)
    total_required = len(matched) + len(missing)
    coverage = 100 * len(matched) / total_required if total_required else 0
    nice_total = len(nice_matched) + len(nice_missing)
    nice_cov = 100 * len(nice_matched) / nice_total if nice_total else 0

    fit: FitAssessment = llm.with_structured_output(FitAssessment).invoke(
        [
            SystemMessage(FIT_SYSTEM),
            HumanMessage(
                f"<resume>\n{format_resume(profile, resume_text)}\n</resume>\n"
                f"<job>\n{format_job(job)}\n</job>"
            ),
        ]
    )
    return MatchResult(
        score=compute_score(coverage, fit.fit, nice_cov, bool(total_required)),
        skill_coverage=round(coverage),
        fit=fit.fit,
        matched_skills=matched,
        missing_skills=missing,
        matched_nice_to_have=nice_matched,
        strengths=fit.strengths,
        gaps=fit.gaps,
        rationale=fit.rationale,
    )
