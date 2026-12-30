from __future__ import annotations

from typing import Protocol

from job_agent.schemas import JobPosting, SearchQuery


class JobSource(Protocol):
    def find(self, query: SearchQuery) -> list[JobPosting]: ...
