"""Live job discovery: Tavily search (job boards) -> Tavily extract (full text) -> LLM parse."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_tavily import TavilyExtract, TavilySearch
from tenacity import retry, stop_after_attempt, wait_exponential

from job_agent.config import Settings
from job_agent.prompts import JOB_EXTRACT_SYSTEM
from job_agent.schemas import JobExtraction, JobPosting, SearchQuery

logger = logging.getLogger(__name__)

PAGE_CHARS = 9000
MAX_WORKERS = 4


def build_queries(query: SearchQuery) -> list[str]:
    loc = query.location.strip()
    remote = "remote " if query.remote_only else ""
    return [
        f"{remote}{query.title} job opening {loc}".strip(),
        f"{remote}{query.title} {loc} careers apply now".strip(),
    ]


def _domain(url: str) -> str:
    return (urlparse(url).hostname or "").removeprefix("www.")


class TavilyJobSource:
    def __init__(self, settings: Settings, llm: BaseChatModel) -> None:
        self._s = settings
        self._search = TavilySearch(
            max_results=settings.search_max_results,
            search_depth="advanced",
            include_domains=settings.domains,
            topic="general",
        )
        self._extract = TavilyExtract(extract_depth="basic")
        self._parser = llm.with_structured_output(JobExtraction)

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
    def _search_once(self, q: str) -> dict:
        return self._search.invoke({"query": q})

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
    def _extract_once(self, urls: list[str]) -> dict:
        return self._extract.invoke({"urls": urls})

    def _discover_urls(self, query: SearchQuery) -> dict[str, str]:
        found: dict[str, str] = {}  # url -> snippet fallback
        for q in build_queries(query):
            try:
                raw = self._search_once(q)
            except Exception as exc:
                logger.warning("search failed for %r: %s", q, exc)
                continue
            for item in raw.get("results", []) if isinstance(raw, dict) else []:
                if url := item.get("url"):
                    found.setdefault(url, item.get("content") or "")
        return dict(list(found.items())[: query.limit * 2])

    def _page_texts(self, urls: dict[str, str]) -> dict[str, str]:
        texts = dict(urls)  # fall back to search snippets
        try:
            raw = self._extract_once(list(urls)[:20])
            for item in raw.get("results", []) if isinstance(raw, dict) else []:
                if item.get("url") and item.get("raw_content"):
                    texts[item["url"]] = item["raw_content"]
        except Exception as exc:
            logger.warning("extract failed, using snippets only: %s", exc)
        return texts

    def _parse(self, url: str, text: str) -> JobPosting | None:
        try:
            ext: JobExtraction = self._parser.invoke(
                [
                    SystemMessage(JOB_EXTRACT_SYSTEM),
                    HumanMessage(f"<page url='{url}'>\n{text[:PAGE_CHARS]}\n</page>"),
                ]
            )
        except Exception as exc:
            logger.warning("could not parse %s: %s", url, exc)
            return None
        if not (ext.is_job_posting and ext.title.strip() and ext.company.strip()):
            return None
        return JobPosting(
            url=url,
            title=ext.title.strip(),
            company=ext.company.strip(),
            location=ext.location,
            remote=ext.remote,
            seniority=ext.seniority,
            employment_type=ext.employment_type,
            description=ext.description,
            required_skills=ext.required_skills,
            nice_to_have_skills=ext.nice_to_have_skills,
            source=_domain(url),
        )

    def find(self, query: SearchQuery) -> list[JobPosting]:
        urls = self._discover_urls(query)
        if not urls:
            return []
        texts = self._page_texts(urls)
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            parsed = list(pool.map(lambda kv: self._parse(*kv), texts.items()))
        jobs: list[JobPosting] = []
        seen: set[tuple[str, str]] = set()
        for job in parsed:
            if job is None or (query.remote_only and job.remote is False):
                continue
            key = (job.company.lower(), job.title.lower())
            if key not in seen:
                seen.add(key)
                jobs.append(job)
        logger.info("found %d job postings from %d pages", len(jobs), len(texts))
        return jobs[: query.limit]
