"""Pydantic models: LLM structured outputs, domain objects and API payloads."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


# ---------------- LLM structured outputs ----------------
class Experience(BaseModel):
    title: str
    company: str = ""
    highlights: list[str] = Field(default_factory=list)


class ResumeProfile(BaseModel):
    """Facts extracted from a resume. Only what is actually written there."""

    name: str = ""
    email: str = ""
    headline: str = Field(default="", description="Current/target role in a few words.")
    summary: str = ""
    skills: list[str] = Field(
        default_factory=list, description="Technical and professional skills."
    )
    years_experience: float = Field(default=0, ge=0, le=60)
    experience: list[Experience] = Field(default_factory=list)
    education: list[str] = Field(default_factory=list)


class JobExtraction(BaseModel):
    """What the LLM extracts from a scraped web page."""

    is_job_posting: bool = Field(description="False for listings/index/blog/login pages.")
    title: str = ""
    company: str = ""
    location: str = ""
    remote: bool | None = None
    seniority: str = ""
    employment_type: str = ""
    description: str = Field(default="", description="Condensed responsibilities and requirements.")
    required_skills: list[str] = Field(default_factory=list)
    nice_to_have_skills: list[str] = Field(default_factory=list)


class FitAssessment(BaseModel):
    """Experience/seniority fit judged by the LLM (skills overlap is computed in code)."""

    fit: int = Field(ge=0, le=100, description="How well the candidate's experience fits the role.")
    strengths: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    rationale: str = ""


class Suggestion(BaseModel):
    section: str = Field(description="Resume section, e.g. Summary, Skills, Experience.")
    suggestion: str
    reason: str = ""


class ResumeSuggestions(BaseModel):
    summary_rewrite: str = Field(
        default="", description="Tailored 2-3 sentence summary using only real resume facts."
    )
    suggestions: list[Suggestion] = Field(default_factory=list)
    keywords_to_emphasize: list[str] = Field(
        default_factory=list, description="Skills the resume ALREADY shows that this job values."
    )


class CoverLetterDraft(BaseModel):
    subject: str
    body: str


# ---------------- Domain ----------------
class JobPosting(BaseModel):
    url: str
    title: str
    company: str
    location: str = ""
    remote: bool | None = None
    seniority: str = ""
    employment_type: str = ""
    description: str = ""
    required_skills: list[str] = Field(default_factory=list)
    nice_to_have_skills: list[str] = Field(default_factory=list)
    source: str = ""


class SearchQuery(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    location: str = Field(default="", max_length=120)
    remote_only: bool = False
    limit: int = Field(default=8, ge=1, le=30)


class MatchResult(BaseModel):
    score: int = Field(ge=0, le=100)
    skill_coverage: int = Field(ge=0, le=100, description="% of required skills the resume shows.")
    fit: int = Field(ge=0, le=100)
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    matched_nice_to_have: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    rationale: str = ""


class ScoredJob(BaseModel):
    job: JobPosting
    match: MatchResult


class ApplicationStatus(StrEnum):
    FOUND = "found"
    DRAFTED = "drafted"  # materials prepared, waiting for human approval
    APPROVED = "approved"  # human approved; safe to apply
    APPLIED = "applied"
    INTERVIEW = "interview"
    OFFER = "offer"
    CLOSED = "closed"  # rejected / withdrawn / position filled
    SKIPPED = "skipped"  # user not interested


# ---------------- API payloads ----------------
class ResumeOut(BaseModel):
    id: int
    filename: str
    profile: ResumeProfile
    created_at: datetime


class JobOut(JobPosting):
    id: int


class EventOut(BaseModel):
    from_status: str | None
    to_status: str
    note: str
    at: datetime


class ApplicationOut(BaseModel):
    id: int
    resume_id: int
    job: JobOut
    status: ApplicationStatus
    match: MatchResult | None = None
    suggestions: ResumeSuggestions | None = None
    cover_letter_subject: str = ""
    cover_letter: str = ""
    notes: str = ""
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None = None
    applied_at: datetime | None = None
    events: list[EventOut] = Field(default_factory=list)


class SavedSearchOut(BaseModel):
    id: int
    resume_id: int
    title: str
    location: str
    remote_only: bool
    min_score: int
    active: bool
    last_run_at: datetime | None = None


class AlertRunResult(BaseModel):
    searches_run: int
    new_matches: list[ApplicationOut]
