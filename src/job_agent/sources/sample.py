"""Offline job source backed by bundled FICTIONAL postings (demo mode and tests)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from job_agent.schemas import JobPosting, SearchQuery

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "data" / "sample" / "jobs.json"
_WORD = re.compile(r"[a-z0-9+#.]+")
_NOISE = {"engineer", "developer", "senior", "junior", "lead", "the", "a", "and", "of", "for"}


def _terms(text: str) -> set[str]:
    return {w.rstrip("s") for w in _WORD.findall(text.lower()) if w not in _NOISE and len(w) > 1}


class SampleJobSource:
    def __init__(self, path: Path | None = None) -> None:
        self._jobs = [JobPosting(**j) for j in json.loads((path or DEFAULT_PATH).read_text())]

    def find(self, query: SearchQuery) -> list[JobPosting]:
        wanted = _terms(query.title)
        out = []
        for job in self._jobs:
            if query.remote_only and not job.remote:
                continue
            loc = query.location.strip().lower()
            if loc and not job.remote and loc not in job.location.lower():
                continue
            haystack = _terms(f"{job.title} {job.description} {' '.join(job.required_skills)}")
            if not wanted or wanted & haystack:
                out.append(job)
        return out[: query.limit]
