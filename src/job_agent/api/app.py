"""FastAPI service. Auth: optional `X-API-Key` header (set API_KEY); /health is always open."""

from __future__ import annotations

import hmac
import logging

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from job_agent import __version__
from job_agent.config import Settings, get_settings
from job_agent.errors import JobAgentError, NotFoundError, ValidationError
from job_agent.factory import build_service
from job_agent.schemas import (
    AlertRunResult,
    ApplicationOut,
    ApplicationStatus,
    ResumeOut,
    SavedSearchOut,
    SearchQuery,
)
from job_agent.service import JobAgentService

logger = logging.getLogger(__name__)


class CoverLetterIn(BaseModel):
    subject: str = Field(default="", max_length=300)
    body: str = Field(min_length=1, max_length=10_000)


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)


class StatusIn(BaseModel):
    status: ApplicationStatus
    note: str = Field(default="", max_length=2000)


class NotesIn(BaseModel):
    notes: str = Field(max_length=10_000)


class SearchIn(SearchQuery):
    resume_id: int


class SavedSearchIn(SearchQuery):
    resume_id: int
    min_score: int = Field(default=60, ge=0, le=100)


def create_app(service: JobAgentService | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    svc_holder: dict[str, JobAgentService] = {}
    if service:
        svc_holder["svc"] = service

    def get_service() -> JobAgentService:
        if "svc" not in svc_holder:  # lazy: lets /health work without credentials
            svc_holder["svc"] = build_service(settings)
        return svc_holder["svc"]

    def require_key(x_api_key: str | None = Header(default=None)) -> None:
        if settings.api_key and not hmac.compare_digest(
            (x_api_key or "").encode(), settings.api_key.get_secret_value().encode()
        ):
            raise HTTPException(status_code=401, detail="Invalid or missing API key.")

    app = FastAPI(title="AI Job Application Agent", version=__version__)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(NotFoundError)
    async def _nf(_, exc: NotFoundError):
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(ValidationError)
    async def _ve(_, exc: ValidationError):
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(JobAgentError)
    async def _je(_, exc: JobAgentError):
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "version": __version__,
            "demo_mode": settings.demo_mode,
            "missing_credentials": settings.missing_credentials(),
        }

    auth = [Depends(require_key)]

    # ----- resumes -----
    @app.post("/resumes", response_model=ResumeOut, status_code=201, dependencies=auth)
    async def upload_resume(
        file: UploadFile = File(...), svc: JobAgentService = Depends(get_service)
    ):
        data = await file.read(settings.max_resume_mb * 1024 * 1024 + 1)
        return svc.add_resume(file.filename or "resume", data)

    @app.get("/resumes", response_model=list[ResumeOut], dependencies=auth)
    def list_resumes(svc: JobAgentService = Depends(get_service)):
        return svc.list_resumes()

    @app.delete("/resumes/{resume_id}", status_code=204, dependencies=auth)
    def delete_resume(resume_id: int, svc: JobAgentService = Depends(get_service)):
        svc.delete_resume(resume_id)

    # ----- search & applications -----
    @app.post("/search", response_model=list[ApplicationOut], dependencies=auth)
    def search(body: SearchIn, svc: JobAgentService = Depends(get_service)):
        return svc.search(body.resume_id, SearchQuery(**body.model_dump(exclude={"resume_id"})))

    @app.get("/applications", response_model=list[ApplicationOut], dependencies=auth)
    def applications(
        resume_id: int | None = None,
        status: ApplicationStatus | None = None,
        min_score: int = Query(default=0, ge=0, le=100),
        svc: JobAgentService = Depends(get_service),
    ):
        return svc.list_applications(resume_id, status, min_score)

    @app.get("/applications/{app_id}", response_model=ApplicationOut, dependencies=auth)
    def application(app_id: int, svc: JobAgentService = Depends(get_service)):
        return svc.get_application(app_id)

    @app.post("/applications/{app_id}/prepare", response_model=ApplicationOut, dependencies=auth)
    def prepare(app_id: int, svc: JobAgentService = Depends(get_service)):
        return svc.prepare(app_id)

    @app.patch(
        "/applications/{app_id}/cover-letter", response_model=ApplicationOut, dependencies=auth
    )
    def edit_letter(app_id: int, body: CoverLetterIn, svc: JobAgentService = Depends(get_service)):
        return svc.update_cover_letter(app_id, body.subject, body.body)

    @app.post("/applications/{app_id}/approve", response_model=ApplicationOut, dependencies=auth)
    def approve(
        app_id: int, body: NoteIn | None = None, svc: JobAgentService = Depends(get_service)
    ):
        return svc.approve(app_id, body.note if body else "")

    @app.post("/applications/{app_id}/skip", response_model=ApplicationOut, dependencies=auth)
    def skip(app_id: int, body: NoteIn | None = None, svc: JobAgentService = Depends(get_service)):
        return svc.skip(app_id, body.note if body else "")

    @app.post("/applications/{app_id}/applied", response_model=ApplicationOut, dependencies=auth)
    def applied(
        app_id: int, body: NoteIn | None = None, svc: JobAgentService = Depends(get_service)
    ):
        return svc.mark_applied(app_id, body.note if body else "")

    @app.post("/applications/{app_id}/status", response_model=ApplicationOut, dependencies=auth)
    def set_status(app_id: int, body: StatusIn, svc: JobAgentService = Depends(get_service)):
        return svc.transition(app_id, body.status, body.note)

    @app.put("/applications/{app_id}/notes", response_model=ApplicationOut, dependencies=auth)
    def notes(app_id: int, body: NotesIn, svc: JobAgentService = Depends(get_service)):
        return svc.set_notes(app_id, body.notes)

    # ----- alerts -----
    @app.post("/alerts", response_model=SavedSearchOut, status_code=201, dependencies=auth)
    def create_alert(body: SavedSearchIn, svc: JobAgentService = Depends(get_service)):
        query = SearchQuery(**body.model_dump(exclude={"resume_id", "min_score"}))
        return svc.create_saved_search(body.resume_id, query, body.min_score)

    @app.get("/alerts", response_model=list[SavedSearchOut], dependencies=auth)
    def list_alerts(resume_id: int | None = None, svc: JobAgentService = Depends(get_service)):
        return svc.list_saved_searches(resume_id)

    @app.delete("/alerts/{search_id}", status_code=204, dependencies=auth)
    def delete_alert(search_id: int, svc: JobAgentService = Depends(get_service)):
        svc.delete_saved_search(search_id)

    @app.post("/alerts/run", response_model=AlertRunResult, dependencies=auth)
    def run_alerts(svc: JobAgentService = Depends(get_service)):
        return svc.run_alerts()

    return app


def app_factory() -> FastAPI:  # uvicorn --factory job_agent.api.app:app_factory
    return create_app()
