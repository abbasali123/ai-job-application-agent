"""Application service: orchestrates graphs, persistence, approval workflow and alerts."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx
from langchain_core.language_models import BaseChatModel
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from job_agent.agents.discover import build_discover_graph
from job_agent.agents.prepare import build_prepare_graph
from job_agent.config import Settings
from job_agent.db import (
    ApplicationEventRow,
    ApplicationRow,
    Base,
    JobRow,
    ResumeRow,
    SavedSearchRow,
    make_engine,
    make_session_factory,
)
from job_agent.errors import NotFoundError, ValidationError
from job_agent.resume import extract_resume_text, parse_resume
from job_agent.schemas import (
    AlertRunResult,
    ApplicationOut,
    ApplicationStatus,
    EventOut,
    JobOut,
    JobPosting,
    MatchResult,
    ResumeOut,
    ResumeProfile,
    ResumeSuggestions,
    SavedSearchOut,
    ScoredJob,
    SearchQuery,
)
from job_agent.sources.base import JobSource
from job_agent.workflow import check_transition

logger = logging.getLogger(__name__)
S = ApplicationStatus


def _now() -> datetime:
    return datetime.now(UTC)


class JobAgentService:
    def __init__(
        self,
        settings: Settings,
        llm: BaseChatModel,
        source: JobSource,
        session_factory: sessionmaker[Session] | None = None,
    ) -> None:
        self.settings = settings
        self.llm = llm
        self.source = source
        if session_factory is None:
            engine = make_engine(settings.database_url)
            if settings.auto_create_tables:
                Base.metadata.create_all(engine)
            session_factory = make_session_factory(engine)
        self._sf = session_factory
        self._discover = build_discover_graph(llm, source, settings)
        self._prepare = build_prepare_graph(llm)

    # ---------- resumes ----------
    def add_resume(self, filename: str, data: bytes) -> ResumeOut:
        text = extract_resume_text(filename, data, self.settings)
        profile = parse_resume(self.llm, text)
        with self._sf() as s:
            row = ResumeRow(filename=filename[:255], text=text, profile=profile.model_dump())
            s.add(row)
            s.commit()
            return self._resume_out(row)

    def list_resumes(self) -> list[ResumeOut]:
        with self._sf() as s:
            rows = s.scalars(select(ResumeRow).order_by(ResumeRow.id.desc())).all()
            return [self._resume_out(r) for r in rows]

    def get_resume(self, resume_id: int) -> ResumeOut:
        with self._sf() as s:
            return self._resume_out(self._resume(s, resume_id))

    def delete_resume(self, resume_id: int) -> None:
        with self._sf() as s:
            s.delete(self._resume(s, resume_id))
            s.commit()

    # ---------- search ----------
    def search(self, resume_id: int, query: SearchQuery) -> list[ApplicationOut]:
        """Find and score jobs, persist them as 'found' applications, return best first."""
        with self._sf() as s:
            resume = self._resume(s, resume_id)
            profile = ResumeProfile(**resume.profile)
            resume_text = resume.text
        result = self._discover.invoke(
            {"profile": profile, "resume_text": resume_text, "query": query}
        )
        ranked: list[ScoredJob] = result.get("ranked", [])
        return self._persist_scored(resume_id, ranked)

    def _persist_scored(self, resume_id: int, ranked: list[ScoredJob]) -> list[ApplicationOut]:
        out: list[ApplicationRow] = []
        with self._sf() as s:
            for item in ranked:
                job = self._upsert_job(s, item.job)
                app = s.scalar(
                    select(ApplicationRow).where(
                        ApplicationRow.resume_id == resume_id, ApplicationRow.job_id == job.id
                    )
                )
                if app is None:
                    app = ApplicationRow(
                        resume_id=resume_id,
                        job=job,
                        status=S.FOUND.value,
                        match_score=item.match.score,
                        match=item.match.model_dump(),
                    )
                    s.add(app)
                    s.flush()
                    self._event(s, app, None, S.FOUND, "Discovered by search")
                else:  # re-scored; never touch status or drafts
                    app.match_score = item.match.score
                    app.match = item.match.model_dump()
                out.append(app)
            s.commit()
            return [self._app_out(a) for a in out]

    @staticmethod
    def _upsert_job(s: Session, posting: JobPosting) -> JobRow:
        job = s.scalar(select(JobRow).where(JobRow.url == posting.url))
        data = posting.model_dump()
        if job is None:
            job = JobRow(**data)
            s.add(job)
            s.flush()
        else:
            for k, v in data.items():
                setattr(job, k, v)
        return job

    # ---------- applications ----------
    def list_applications(
        self,
        resume_id: int | None = None,
        status: ApplicationStatus | None = None,
        min_score: int = 0,
    ) -> list[ApplicationOut]:
        with self._sf() as s:
            stmt = select(ApplicationRow).where(ApplicationRow.match_score >= min_score)
            if resume_id is not None:
                stmt = stmt.where(ApplicationRow.resume_id == resume_id)
            if status is not None:
                stmt = stmt.where(ApplicationRow.status == status.value)
            stmt = stmt.order_by(ApplicationRow.match_score.desc(), ApplicationRow.id)
            return [self._app_out(a) for a in s.scalars(stmt).unique().all()]

    def get_application(self, app_id: int) -> ApplicationOut:
        with self._sf() as s:
            return self._app_out(self._app(s, app_id))

    def prepare(self, app_id: int) -> ApplicationOut:
        """Generate tailored resume suggestions + cover letter. Status -> drafted (not approved)."""
        with self._sf() as s:
            app = self._app(s, app_id)
            if app.status not in {S.FOUND, S.DRAFTED, S.APPROVED}:
                raise ValidationError(f"Cannot prepare materials for a '{app.status}' application.")
            state = {
                "profile": ResumeProfile(**app.resume.profile),
                "resume_text": app.resume.text,
                "job": JobPosting(**self._job_dict(app.job)),
                "match": MatchResult(**(app.match or {})),
            }
        result = self._prepare.invoke(state)
        with self._sf() as s:
            app = self._app(s, app_id)
            app.suggestions = result["suggestions"].model_dump()
            app.cover_letter_subject = result["letter"].subject
            app.cover_letter = result["letter"].body
            app.approved_at = None
            prev = S(app.status)
            check_transition(prev, S.DRAFTED)
            app.status = S.DRAFTED.value
            self._event(s, app, prev, S.DRAFTED, "Materials generated; awaiting human approval")
            s.commit()
            return self._app_out(app)

    def update_cover_letter(self, app_id: int, subject: str, body: str) -> ApplicationOut:
        if not body.strip():
            raise ValidationError("Cover letter cannot be empty.")
        with self._sf() as s:
            app = self._app(s, app_id)
            if app.status in {S.APPLIED, S.INTERVIEW, S.OFFER, S.CLOSED}:
                raise ValidationError("Cover letter is locked once the application is submitted.")
            app.cover_letter_subject = subject
            app.cover_letter = body
            if app.status == S.APPROVED:  # edits invalidate the approval
                app.status = S.DRAFTED.value
                app.approved_at = None
                self._event(
                    s, app, S.APPROVED, S.DRAFTED, "Cover letter edited; re-approval needed"
                )
            s.commit()
            return self._app_out(app)

    def transition(self, app_id: int, target: ApplicationStatus, note: str = "") -> ApplicationOut:
        with self._sf() as s:
            app = self._app(s, app_id)
            current = S(app.status)
            check_transition(current, target, cover_letter=app.cover_letter)
            app.status = target.value
            if target == S.APPROVED:
                app.approved_at = _now()
            elif target == S.APPLIED:
                app.applied_at = _now()
            self._event(s, app, current, target, note)
            s.commit()
            return self._app_out(app)

    def approve(self, app_id: int, note: str = "") -> ApplicationOut:
        return self.transition(app_id, S.APPROVED, note or "Approved by user")

    def skip(self, app_id: int, note: str = "") -> ApplicationOut:
        return self.transition(app_id, S.SKIPPED, note or "Skipped by user")

    def mark_applied(self, app_id: int, note: str = "") -> ApplicationOut:
        """The user confirms THEY submitted the application. The system never submits anything."""
        return self.transition(app_id, S.APPLIED, note or "Marked applied by user")

    def set_notes(self, app_id: int, notes: str) -> ApplicationOut:
        with self._sf() as s:
            app = self._app(s, app_id)
            app.notes = notes
            s.commit()
            return self._app_out(app)

    # ---------- alerts ----------
    def create_saved_search(
        self, resume_id: int, query: SearchQuery, min_score: int = 60
    ) -> SavedSearchOut:
        with self._sf() as s:
            self._resume(s, resume_id)
            row = SavedSearchRow(
                resume_id=resume_id,
                title=query.title,
                location=query.location,
                remote_only=query.remote_only,
                min_score=min_score,
            )
            s.add(row)
            s.commit()
            return SavedSearchOut.model_validate(row, from_attributes=True)

    def list_saved_searches(self, resume_id: int | None = None) -> list[SavedSearchOut]:
        with self._sf() as s:
            stmt = select(SavedSearchRow).order_by(SavedSearchRow.id)
            if resume_id is not None:
                stmt = stmt.where(SavedSearchRow.resume_id == resume_id)
            return [SavedSearchOut.model_validate(r, from_attributes=True) for r in s.scalars(stmt)]

    def delete_saved_search(self, search_id: int) -> None:
        with self._sf() as s:
            row = s.get(SavedSearchRow, search_id)
            if row is None:
                raise NotFoundError(f"Saved search {search_id} not found.")
            s.delete(row)
            s.commit()

    def run_alerts(self) -> AlertRunResult:
        """Run every active saved search; return only jobs not seen before and above threshold."""
        with self._sf() as s:
            searches = [
                (
                    r.id,
                    r.resume_id,
                    SearchQuery(title=r.title, location=r.location, remote_only=r.remote_only),
                    r.min_score,
                )
                for r in s.scalars(select(SavedSearchRow).where(SavedSearchRow.active.is_(True)))
            ]
        new: list[ApplicationOut] = []
        for sid, resume_id, query, min_score in searches:
            with self._sf() as s:
                known = set(
                    s.scalars(
                        select(ApplicationRow.job_id).where(ApplicationRow.resume_id == resume_id)
                    )
                )
            try:
                found = self.search(resume_id, query)
            except Exception as exc:
                logger.warning("alert search %s failed: %s", sid, exc)
                continue
            new += [
                a for a in found if a.job.id not in known and a.match and a.match.score >= min_score
            ]
            with self._sf() as s:
                if row := s.get(SavedSearchRow, sid):
                    row.last_run_at = _now()
                    s.commit()
        new.sort(key=lambda a: a.match.score if a.match else 0, reverse=True)
        result = AlertRunResult(searches_run=len(searches), new_matches=new)
        if new and self.settings.alert_webhook_url:
            self._notify(result)
        return result

    def _notify(self, result: AlertRunResult) -> None:
        lines = [f"*{len(result.new_matches)} new job match(es)*"] + [
            f"• {a.match.score if a.match else 0}% — {a.job.title} @ {a.job.company} <{a.job.url}>"
            for a in result.new_matches[:10]
        ]
        try:
            httpx.post(
                self.settings.alert_webhook_url, json={"text": "\n".join(lines)}, timeout=10
            ).raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("alert webhook failed: %s", exc)

    # ---------- helpers ----------
    @staticmethod
    def _resume(s: Session, resume_id: int) -> ResumeRow:
        row = s.get(ResumeRow, resume_id)
        if row is None:
            raise NotFoundError(f"Resume {resume_id} not found.")
        return row

    @staticmethod
    def _app(s: Session, app_id: int) -> ApplicationRow:
        row = s.get(ApplicationRow, app_id)
        if row is None:
            raise NotFoundError(f"Application {app_id} not found.")
        return row

    @staticmethod
    def _event(
        s: Session,
        app: ApplicationRow,
        old: ApplicationStatus | str | None,
        new: ApplicationStatus,
        note: str = "",
    ) -> None:
        s.add(
            ApplicationEventRow(
                application=app,
                from_status=str(old.value if isinstance(old, S) else old) if old else None,
                to_status=new.value,
                note=note,
            )
        )

    @staticmethod
    def _job_dict(job: JobRow) -> dict:
        keys = JobPosting.model_fields
        return {k: getattr(job, k) for k in keys}

    @staticmethod
    def _resume_out(row: ResumeRow) -> ResumeOut:
        return ResumeOut(
            id=row.id,
            filename=row.filename,
            profile=ResumeProfile(**row.profile),
            created_at=row.created_at,
        )

    def _app_out(self, app: ApplicationRow) -> ApplicationOut:
        return ApplicationOut(
            id=app.id,
            resume_id=app.resume_id,
            job=JobOut(id=app.job.id, **self._job_dict(app.job)),
            status=S(app.status),
            match=MatchResult(**app.match) if app.match else None,
            suggestions=ResumeSuggestions(**app.suggestions) if app.suggestions else None,
            cover_letter_subject=app.cover_letter_subject,
            cover_letter=app.cover_letter,
            notes=app.notes,
            created_at=app.created_at,
            updated_at=app.updated_at,
            approved_at=app.approved_at,
            applied_at=app.applied_at,
            events=[
                EventOut(from_status=e.from_status, to_status=e.to_status, note=e.note, at=e.at)
                for e in app.events
            ],
        )
