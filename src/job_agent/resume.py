"""Resume ingestion: file -> text -> structured profile."""

from __future__ import annotations

import logging
from io import BytesIO

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from job_agent.config import Settings
from job_agent.errors import ValidationError
from job_agent.prompts import RESUME_PARSE_SYSTEM
from job_agent.schemas import ResumeProfile

logger = logging.getLogger(__name__)

MIN_CHARS = 80
MAX_CHARS = 30_000  # keeps prompts bounded; resumes are rarely longer


def extract_resume_text(filename: str, data: bytes, settings: Settings) -> str:
    if len(data) > settings.max_resume_mb * 1024 * 1024:
        raise ValidationError(f"Resume exceeds the {settings.max_resume_mb} MB limit.")
    name = filename.lower()
    if name.endswith(".pdf") or data.lstrip()[:5] == b"%PDF-":
        try:
            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted:
                raise ValidationError("Encrypted PDFs are not supported.")
            text = "\n".join((p.extract_text() or "") for p in reader.pages)
        except ValidationError:
            raise
        except (PyPdfError, ValueError, KeyError, OSError) as exc:
            raise ValidationError(f"Could not read PDF: {exc}") from exc
    elif name.endswith((".txt", ".md")):
        text = data.decode("utf-8", errors="replace")
    else:
        raise ValidationError("Unsupported resume format. Upload a PDF, .txt or .md file.")
    text = "\n".join(line.rstrip() for line in text.splitlines()).strip()
    if len(text) < MIN_CHARS:
        raise ValidationError("No readable text found in the resume (scanned image PDF?).")
    return text[:MAX_CHARS]


def parse_resume(llm: BaseChatModel, text: str) -> ResumeProfile:
    structured = llm.with_structured_output(ResumeProfile)
    return structured.invoke(
        [SystemMessage(RESUME_PARSE_SYSTEM), HumanMessage(f"<resume>\n{text}\n</resume>")]
    )
