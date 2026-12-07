"""Career endpoints: profile summary, master CV, job-tailored CVs."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.career import service
from app.core.config import Settings, get_settings

router = APIRouter(prefix="/career", tags=["career"])


class TailorRequest(BaseModel):
    job_text: str = ""
    job_url: str = ""


def _fail(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/profile")
def profile(settings: Annotated[Settings, Depends(get_settings)]):
    try:
        return service.profile_summary(service.profile_or_error(settings))
    except service.CareerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/master")
def master(settings: Annotated[Settings, Depends(get_settings)]):
    try:
        return service.render_master(settings)
    except service.CareerError as exc:
        raise _fail(exc) from exc


@router.post("/tailor")
async def tailor(request: TailorRequest, settings: Annotated[Settings, Depends(get_settings)]):
    if not request.job_text.strip() and not request.job_url.strip():
        raise HTTPException(status_code=422, detail="job_text or job_url is required")
    try:
        return await service.tailor_cv(settings, job_text=request.job_text, job_url=request.job_url.strip())
    except service.CareerError as exc:
        raise _fail(exc) from exc


@router.get("/documents")
def documents(settings: Annotated[Settings, Depends(get_settings)]):
    return service.list_documents(settings)


@router.get("/documents/{group}/{stamp}/resume.pdf")
def document(group: str, stamp: str, settings: Annotated[Settings, Depends(get_settings)]):
    try:
        return FileResponse(service.document_pdf(settings, f"{group}/{stamp}"), media_type="application/pdf")
    except service.CareerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
