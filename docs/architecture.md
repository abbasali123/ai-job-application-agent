# Architecture

## Modules (`src/job_agent`)

| Module | Responsibility |
|---|---|
| `config.py` | pydantic-settings; blank env values → unset; credential checks |
| `schemas.py` | LLM structured outputs, domain models, API payloads |
| `resume.py` | file → text (PDF/TXT/MD, size/encryption checks) → `ResumeProfile` |
| `skills.py` | alias normalisation and whole-word skill matching (deterministic) |
| `matching.py` | blends skill coverage, LLM experience-fit and nice-to-haves into a score |
| `sources/` | `JobSource` protocol: `TavilyJobSource` (live), `SampleJobSource` (demo/tests) |
| `agents/discover.py` | LangGraph: find → `Send` fan-out assess → rank |
| `agents/prepare.py` | LangGraph: resume-tailoring and cover-letter agents in parallel |
| `workflow.py` | application status state machine |
| `service.py` | orchestration, persistence, audit events, alerts |
| `db.py` + `migrations/` | SQLAlchemy models, Alembic |
| `api/`, `ui/`, `cli.py` | FastAPI, Streamlit, CLI — thin layers over the service |

## Key decisions

**Score computed in code.** LLMs are unreliable at counting. The required-skill coverage (55%) and nice-to-have coverage (10%) are deterministic; the LLM contributes only an experience/seniority fit (35%) plus strengths/gaps text. Scores are reproducible and explainable.

**Approval is data, not a prompt.** The human-in-the-loop gate lives in `workflow.py` and the DB, not in LangGraph interrupts. It survives restarts, works identically from UI/API/CLI, and is unit-tested:

```
found → drafted → approved → applied → interview → offer → closed
  ↓        ↓          ↓         └──────────┴──────────┘ (closed)
skipped ←──┴──────────┘     (skipped → found to restore)
```

`applied` is only reachable from `approved`; approving needs a non-empty cover letter; editing an approved letter returns it to `drafted`; once applied the letter is locked. Each change writes an `application_events` row.

**No auto-submit.** Application forms differ per company and often sit behind logins/CAPTCHAs; automating submission is brittle and risky. The agent prepares everything and the user submits, then records it.

**Dependency injection.** `JobAgentService(settings, llm, source, session_factory)` lets tests run the real graphs with `DemoLLM` and `SampleJobSource`.

**Fabrication guard.** Prompts forbid inventing facts and receive the list of missing skills as "do not claim".

**Alerts.** `run_alerts()` re-runs active saved searches and returns only jobs not already tracked for that resume and above the threshold; it can POST a summary to a webhook. Run it from cron: `jobs alerts run`.

**Storage.** SQLite for dev/tests, PostgreSQL in prod, same models. Alembic owns the schema in Docker (`AUTO_CREATE_TABLES=false`).
