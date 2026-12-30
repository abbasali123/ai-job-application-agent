"""LangGraph workflow: resume-tailoring agent and cover-letter agent run in parallel.

    START --> tailor ---\\
      \\--> letter -------> END
"""

from __future__ import annotations

from typing import TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from job_agent.matching import format_job, format_resume
from job_agent.prompts import COVER_LETTER_SYSTEM, TAILOR_SYSTEM
from job_agent.schemas import (
    CoverLetterDraft,
    JobPosting,
    MatchResult,
    ResumeProfile,
    ResumeSuggestions,
)


class PrepareState(TypedDict, total=False):
    profile: ResumeProfile
    resume_text: str
    job: JobPosting
    match: MatchResult
    suggestions: ResumeSuggestions
    letter: CoverLetterDraft


def _context(state: PrepareState) -> str:
    match = state["match"]
    return (
        f"<resume>\n{format_resume(state['profile'], state['resume_text'])}\n</resume>\n"
        f"<job>\n{format_job(state['job'])}\n</job>\n"
        f"MATCHED SKILLS: {', '.join(match.matched_skills) or 'none'}\n"
        f"MISSING SKILLS (do not claim): {', '.join(match.missing_skills) or 'none'}\n"
        f"GAPS: {'; '.join(match.gaps) or 'none'}"
    )


def build_prepare_graph(llm: BaseChatModel) -> CompiledStateGraph:
    tailor_llm = llm.with_structured_output(ResumeSuggestions)
    letter_llm = llm.with_structured_output(CoverLetterDraft)

    def tailor(state: PrepareState) -> dict:
        out = tailor_llm.invoke([SystemMessage(TAILOR_SYSTEM), HumanMessage(_context(state))])
        return {"suggestions": out}

    def letter(state: PrepareState) -> dict:
        out = letter_llm.invoke([SystemMessage(COVER_LETTER_SYSTEM), HumanMessage(_context(state))])
        return {"letter": out}

    builder = StateGraph(PrepareState)
    builder.add_node("tailor", tailor)
    builder.add_node("letter", letter)
    builder.add_edge(START, "tailor")
    builder.add_edge(START, "letter")
    builder.add_edge("tailor", END)
    builder.add_edge("letter", END)
    return builder.compile()
