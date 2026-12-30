"""Wire settings -> LLM -> job source -> service."""

from __future__ import annotations

from job_agent.config import Settings, configure_environment, get_settings
from job_agent.llm import get_llm
from job_agent.service import JobAgentService
from job_agent.sources.base import JobSource


def build_service(settings: Settings | None = None) -> JobAgentService:
    settings = settings or get_settings()
    configure_environment(settings)
    llm = get_llm(settings)
    source: JobSource
    if settings.demo_mode:
        from job_agent.sources.sample import SampleJobSource

        source = SampleJobSource()
    else:
        from job_agent.sources.tavily import TavilyJobSource

        source = TavilyJobSource(settings, llm)
    return JobAgentService(settings, llm, source)
