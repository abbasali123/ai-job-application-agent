"""LangGraph workflow: find jobs -> assess every job in parallel -> rank.

START -> find_jobs --(Send x N)--> assess --> rank -> END
             \\--(no jobs)--> END
"""

from __future__ import annotations

import logging
import operator
from typing import Annotated, TypedDict

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Send

from job_agent.config import Settings
from job_agent.matching import assess_job
from job_agent.schemas import JobPosting, ResumeProfile, ScoredJob, SearchQuery
from job_agent.sources.base import JobSource

logger = logging.getLogger(__name__)


class DiscoverState(TypedDict, total=False):
    profile: ResumeProfile
    resume_text: str
    query: SearchQuery
    jobs: list[JobPosting]
    scored: Annotated[list[ScoredJob], operator.add]
    ranked: list[ScoredJob]


class AssessInput(TypedDict):
    job: JobPosting
    profile: ResumeProfile
    resume_text: str


def build_discover_graph(
    llm: BaseChatModel, source: JobSource, settings: Settings
) -> CompiledStateGraph:
    def find_jobs(state: DiscoverState) -> dict:
        return {"jobs": source.find(state["query"])}

    def fan_out(state: DiscoverState):
        jobs = state.get("jobs", [])[: settings.max_jobs_assessed]
        if not jobs:
            return END
        return [
            Send(
                "assess",
                {"job": j, "profile": state["profile"], "resume_text": state["resume_text"]},
            )
            for j in jobs
        ]

    def assess(payload: AssessInput) -> dict:
        try:
            match = assess_job(llm, payload["profile"], payload["resume_text"], payload["job"])
        except Exception as exc:  # one bad job must not sink the whole search
            logger.warning("assessment failed for %s: %s", payload["job"].url, exc)
            return {"scored": []}
        return {"scored": [ScoredJob(job=payload["job"], match=match)]}

    def rank(state: DiscoverState) -> dict:
        ranked = sorted(state.get("scored", []), key=lambda s: s.match.score, reverse=True)
        return {"ranked": ranked}

    builder = StateGraph(DiscoverState)
    builder.add_node("find_jobs", find_jobs)
    builder.add_node("assess", assess)
    builder.add_node("rank", rank)
    builder.add_edge(START, "find_jobs")
    builder.add_conditional_edges("find_jobs", fan_out, ["assess", END])
    builder.add_edge("assess", "rank")
    builder.add_edge("rank", END)
    return builder.compile()
