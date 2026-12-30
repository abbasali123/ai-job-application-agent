"""Offline demo mode: a deterministic stand-in for the chat model (no API keys needed).

It implements just enough of the LangChain chat-model surface (`with_structured_output(...)
.invoke(messages)`) for every real code path (graphs, matching, persistence, approval flow) to run.
Outputs are heuristic/template-based and clearly NOT real LLM quality. Never used in production.
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel

from job_agent.schemas import (
    CoverLetterDraft,
    Experience,
    FitAssessment,
    JobExtraction,
    ResumeProfile,
    ResumeSuggestions,
    Suggestion,
)

VOCAB = [
    "Python", "SQL", "PostgreSQL", "MySQL", "MongoDB", "Redis", "Docker", "Kubernetes", "AWS",
    "GCP", "Azure", "Terraform", "CI/CD", "GitHub Actions", "FastAPI", "Flask", "Django",
    "LangChain", "LangGraph", "RAG", "LLM", "PyTorch", "TensorFlow", "scikit-learn", "Pandas",
    "NumPy", "Spark", "Airflow", "dbt", "Kafka", "TypeScript", "JavaScript", "React", "Node.js",
    "Go", "Java", "REST", "GraphQL", "Git", "Linux", "Prometheus", "Grafana", "Streamlit",
    "Pydantic", "SQLAlchemy", "Pytest", "OpenAI", "Hugging Face", "MLOps", "Vector databases",
]  # fmt: skip
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_YEARS = re.compile(r"(\d+(?:\.\d+)?)\+?\s*(?:years|yrs)", re.I)
_SENIORITY = {
    "intern": 0,
    "junior": 1,
    "mid": 3,
    "senior": 5,
    "staff": 8,
    "lead": 7,
    "principal": 10,
}


def _block(text: str, tag: str) -> str:
    m = re.search(rf"<{tag}[^>]*>\n?(.*?)\n?</{tag}>", text, re.S)
    return m.group(1) if m else ""


def _line(text: str, label: str) -> str:
    m = re.search(rf"^{re.escape(label)}:\s*(.*)$", text, re.M)
    return m.group(1).strip() if m else ""


def _skills_in(text: str) -> list[str]:
    found = []
    for skill in VOCAB:
        if re.search(rf"(?<![\w+#]){re.escape(skill)}(?![\w+#])", text, re.I):
            found.append(skill)
    return found


class _Structured:
    def __init__(self, schema: type[BaseModel]) -> None:
        self.schema = schema

    def invoke(self, messages: list[Any], *_: Any, **__: Any) -> BaseModel:
        human = str(messages[-1].content)
        handler = {
            "ResumeProfile": self._resume,
            "JobExtraction": self._job,
            "FitAssessment": self._fit,
            "ResumeSuggestions": self._tailor,
            "CoverLetterDraft": self._letter,
        }[self.schema.__name__]
        return handler(human)

    # ----- handlers -----
    def _resume(self, human: str) -> ResumeProfile:
        text = _block(human, "resume")
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        email = (_EMAIL.search(text) or [""])[0]
        years = max((float(y) for y in _YEARS.findall(text)), default=0.0)
        exp: list[Experience] = []
        for i, ln in enumerate(lines):
            if " at " in ln and len(ln) < 90 and not ln.startswith(("-", "*")):
                title, company = ln.lstrip("#* ").split(" at ", 1)
                bullets = []
                for nxt in lines[i + 1 : i + 6]:
                    if nxt.startswith(("-", "*")):
                        bullets.append(nxt.lstrip("-* "))
                    else:
                        break
                exp.append(
                    Experience(title=title.strip(), company=company.strip(), highlights=bullets)
                )
        return ResumeProfile(
            name=lines[0].lstrip("# ").strip() if lines else "",
            email=email,
            headline=lines[1] if len(lines) > 1 and len(lines[1]) < 100 else "",
            summary="",
            skills=_skills_in(text),
            years_experience=min(years, 60),
            experience=exp[:6],
        )

    def _job(self, human: str) -> JobExtraction:
        text = _block(human, "page")
        if len(text) < 200:
            return JobExtraction(is_job_posting=False)
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        return JobExtraction(
            is_job_posting=True,
            title=lines[0][:120],
            company="Unknown",
            description=text[:1500],
            required_skills=_skills_in(text)[:8],
        )

    def _fit(self, human: str) -> FitAssessment:
        resume, job = _block(human, "resume"), _block(human, "job")
        first = resume.splitlines()[0] if resume else "{}"
        try:
            prof = json.loads(first)
        except json.JSONDecodeError:
            prof = {}
        years = float(prof.get("years_experience") or 0)
        sen = _line(job, "Seniority").lower()
        need = next((v for k, v in _SENIORITY.items() if k in sen), 3)
        title_words = set(re.findall(r"[a-z]+", _line(job, "Title").lower())) - {"senior", "junior"}
        head = set(re.findall(r"[a-z]+", (prof.get("headline") or "").lower()))
        overlap = len(title_words & head) / max(len(title_words), 1)
        seniority_fit = 100 if years >= need else max(25, 100 - int((need - years) * 18))
        fit = round(0.9 * (0.65 * seniority_fit + 0.35 * (40 + 60 * overlap)))
        strengths = []
        if years >= need:
            strengths.append(f"{years:g} years of experience meets the {sen or 'stated'} level.")
        if overlap > 0.3:
            strengths.append("Current role closely mirrors the target title.")
        strengths.append("Hands-on project experience relevant to the stack.")
        gaps = []
        if years < need:
            gaps.append(f"Role expects about {need} years; resume shows {years:g}.")
        if overlap <= 0.3:
            gaps.append("Recent titles differ from this role's focus.")
        gaps.append("Limited evidence of the domain-specific scale described.")
        return FitAssessment(
            fit=max(0, min(100, fit)),
            strengths=strengths[:4],
            gaps=gaps[:4],
            rationale="[demo] Heuristic fit from years of experience and title overlap.",
        )

    def _tailor(self, human: str) -> ResumeSuggestions:
        matched = [s.strip() for s in _line(human, "MATCHED SKILLS").split(",") if s.strip()]
        missing = [s.strip() for s in _line(human, "MISSING SKILLS (do not claim)").split(",")]
        missing = [m for m in missing if m and m != "none"]
        matched = [m for m in matched if m != "none"]
        job = _block(human, "job")
        title, company = _line(job, "Title"), _line(job, "Company")
        sugg = [
            Suggestion(
                section="Skills",
                suggestion=f"Move {', '.join(matched[:4]) or 'your strongest skills'} to the top.",
                reason="These are explicitly required by the posting.",
            ),
            Suggestion(
                section="Experience",
                suggestion="Lead each bullet with a measurable outcome (latency, cost, adoption).",
                reason=f"{company} screens for impact, not task lists.",
            ),
        ]
        for m in missing[:2]:
            sugg.append(
                Suggestion(
                    section="Learning",
                    suggestion=f"Build a small project using {m} and link it in your portfolio.",
                    reason=f"{m} is required but not on your resume (add it once real).",
                )
            )
        return ResumeSuggestions(
            summary_rewrite=(
                f"[demo] Engineer targeting the {title} role at {company}, "
                f"with hands-on experience in {', '.join(matched[:3]) or 'relevant technologies'}."
            ),
            suggestions=sugg,
            keywords_to_emphasize=matched[:6],
        )

    def _letter(self, human: str) -> CoverLetterDraft:
        resume, job = _block(human, "resume"), _block(human, "job")
        try:
            prof = json.loads(resume.splitlines()[0])
        except (json.JSONDecodeError, IndexError):
            prof = {}
        name = prof.get("name") or "The Candidate"
        title, company = _line(job, "Title"), _line(job, "Company")
        matched = [s.strip() for s in _line(human, "MATCHED SKILLS").split(",") if s.strip()]
        matched = [m for m in matched if m != "none"]
        exp = (prof.get("experience") or [{}])[0]
        highlight = (exp.get("highlights") or ["delivered production systems end to end"])[0]
        body = (
            f"Dear {company} hiring team,\n\n"
            f"I'm excited to apply for the {title} position. {company}'s focus is a strong match "
            f"for the work I enjoy most, and my background in "
            f"{', '.join(matched[:3]) or 'software engineering'} maps directly to your needs.\n\n"
            f"In my recent role as {exp.get('title', 'an engineer')}"
            f"{' at ' + exp['company'] if exp.get('company') else ''}, I {highlight[:1].lower()}"
            f"{highlight[1:].rstrip('.')}. I bring the same ownership and bias for shipping to "
            f"this team.\n\n"
            f"I would welcome the chance to discuss how I can contribute. Thank you.\n\n"
            f"Sincerely,\n{name}\n\n[demo-mode template letter]"
        )
        return CoverLetterDraft(subject=f"Application: {title} - {name}", body=body)


class DemoLLM:
    """Duck-typed stand-in for a LangChain chat model."""

    def with_structured_output(self, schema: type[BaseModel], **_: Any) -> _Structured:
        return _Structured(schema)
