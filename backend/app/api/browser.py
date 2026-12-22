"""Browser companion bridge for the Aya extension. Every route needs the pairing token."""

from __future__ import annotations

import hashlib
from pathlib import Path
import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.browser import audit, pairing, snapshots
from app.browser.entries import entries
from app.browser.values import KEYS, values_for
from app.career import service, answer_store
from app.career.answer_context import long_form, question_eligible
from app.career.answers import AnswerRequest, SaveRequest, answer_questions, context, text_cap
from app.core.config import Settings, get_settings

router = APIRouter(prefix="/browser", tags=["browser"])


def paired(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> Settings:
    pairing.check(request, settings.data_dir)
    return settings


Paired = Annotated[Settings, Depends(paired)]


class AuditBatch(BaseModel):
    events: list[dict[str, Any]] = Field(default_factory=list, max_length=500)


def _profile(settings: Settings):
    try:
        return service.profile_or_error(settings)
    except service.CareerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/ping")
def ping(settings: Paired):
    profile = service.load_profile(settings.data_dir)
    return dict(ok=True, profile=profile is not None, keys=list(KEYS))


@router.get("/profile-values")
def profile_values(settings: Paired, keys: Annotated[str, Query(max_length=2000)] = ""):
    wanted = [key.strip() for key in keys.split(",") if key.strip()]
    return dict(values=values_for(_profile(settings), wanted))


@router.get("/profile-entries")
def profile_entries(settings: Paired):
    """Education, work, internship, project and language entries for repeatable form sections."""
    return entries(_profile(settings))


@router.get("/documents")
def documents(settings: Paired):
    """CVs the extension may upload: the master CV, then tailored CVs (newest first)."""
    items = []
    master = service.master_pdf(settings)
    if master.is_file():
        items.append(dict(id="master", title="Master CV", company="", url="",
                          sha256=hashlib.sha256(master.read_bytes()).hexdigest()))
    for document in service.list_documents(settings):
        items.append(dict(id=document["id"], title=document["title"], company=document["company"],
                          url=document["url"], created_at=document["created_at"], sha256=document["pdf_sha256"]))
    return dict(documents=items)


def _upload_name(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") or "Resume"
    return f"{stem}_CV.pdf"


@router.get("/document")
def document(settings: Paired, id: Annotated[str, Query(max_length=300)]):
    try:
        path: Path = service.master_pdf(settings) if id == "master" else service.document_pdf(settings, id)
        if not path.is_file():
            raise service.CareerError("unknown document")
    except service.CareerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    data = path.read_bytes()
    name = _upload_name(_profile(settings).identity.name)
    return Response(content=data, media_type="application/pdf",
                    headers={"X-Aya-Sha256": hashlib.sha256(data).hexdigest(), "X-Aya-Filename": name,
                             "Access-Control-Expose-Headers": "X-Aya-Sha256, X-Aya-Filename"})


@router.post("/audit")
def add_audit(batch: AuditBatch, settings: Paired):
    return dict(recorded=audit.record(settings.data_dir, batch.events))


@router.get("/audit")
def list_audit(settings: Paired, limit: Annotated[int, Query(ge=1, le=1000)] = 100):
    return dict(events=audit.recent(settings.data_dir, limit))


@router.post("/answers")
async def answers(batch: AnswerRequest, settings: Paired):
    return await answer_questions(settings, _profile(settings), batch)


@router.post("/answers/save")
def save_answer(batch: SaveRequest, settings: Paired):
    question = batch.question
    scope = context(batch, question, _profile(settings))
    if scope["scope_type"] == "application" and not scope["scope_value"]:
        # Without a posting id or title+company the answer could never be matched again; it would only
        # block the question on later forms. Nothing is written.
        return dict(saved=False, applicable=False, reason="no_job_identity")
    # Drafts and answers that only hold for one application are stored as long-form application records.
    application = batch.remember == "application" or (
        batch.remember == "question" and not question_eligible(question, batch.job.model_dump()))
    is_long = long_form(question) or batch.remember == "application"
    try:
        record = answer_store.save(settings.data_dir, question.question, question.options, question.multi, scope,
                                   batch.answer, section=question.section, placeholder=question.placeholder,
                                   helper=question.helper, text_max=text_cap(question),
                                   long_form=is_long and (application or scope["scope_type"] == "application"),
                                   input=question.input)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return dict(saved=True, applicable=bool(record["scope_value"]))


@router.post("/snapshot")
async def snapshot(request: Request, settings: Paired):
    capture = await snapshots.read_snapshot(request)
    relative = snapshots.save(settings.data_dir, capture)
    audit.record(settings.data_dir, [dict(action="snapshot", outcome="saved")])
    return dict(path=relative)
