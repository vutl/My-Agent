"""Research lifecycle and evidence inspection; page text is never an API response."""
from datetime import datetime
import json
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pathlib import Path

from app.services.research_workspace import owned_path
from pydantic import BaseModel, Field, field_validator

from app.core.config import Settings, get_settings
from app.db.sqlite import connect
from app.services.research import ANGLES, DEPTHS, HINTS, ResearchStore, _json, start_research
from app.services.research_schedule import ResearchSchedules
from app.services.tasks import _append_event, utc_now

router = APIRouter(prefix="/research", tags=["research"])
Config = Annotated[Settings, Depends(get_settings)]
Depth = Literal["quick", "standard", "deep"]


class CreateResearch(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None
    depth: Depth = "standard"
    auto_approve: bool = False
    collection_id: str | None = None

    @field_validator("question")
    @classmethod
    def question_not_blank(cls, value):
        if not value.strip():
            raise ValueError("question must not be blank")
        return value.strip()


class PlanQuestion(BaseModel):
    text: str = Field(min_length=5, max_length=300)
    angle: str = "background"
    source_hints: list[str] | None = None

    @field_validator("source_hints")
    @classmethod
    def valid_hints(cls, value):
        if value is not None and (not value or set(value) - HINTS):
            raise ValueError("unknown source hint")
        return value

    @field_validator("angle")
    @classmethod
    def valid_angle(cls, value):
        if value not in ANGLES:
            raise ValueError("unknown angle")
        return value

    @field_validator("text")
    @classmethod
    def valid_text(cls, value):
        if len(value.strip()) < 5:
            raise ValueError("subquestion too short")
        return value.strip()


class ApprovePlan(BaseModel):
    action: Literal["start", "cancel"]
    subquestions: list[PlanQuestion] | None = Field(default=None, min_length=1, max_length=12)
    depth: Depth | None = None


def _store(settings, task_id):
    store = ResearchStore(settings.sqlite_db_path, settings.data_dir)
    if store.get(task_id) is None:
        raise HTTPException(404, "Research run not found")
    return store


@router.post("", status_code=201)
def create(body: CreateResearch, settings: Config):
    try:
        task_id = start_research(settings=settings, **body.model_dump())
    except (ValueError, KeyError, sqlite3.IntegrityError):
        raise HTTPException(422, "Invalid research request") from None
    return {"task_id": task_id}


class CreateSchedule(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    every: Literal["daily", "weekly"] = "weekly"
    start: datetime | None = None
    depth: Depth = "quick"
    collection_id: str | None = None


@router.get("/schedules")
def schedules(settings: Config):
    return ResearchSchedules(settings).list()


@router.post("/schedules", status_code=201)
def add_schedule(body: CreateSchedule, settings: Config):
    try:
        return ResearchSchedules(settings).add(body.question, every=body.every, start=body.start, depth=body.depth,
                                               collection_id=body.collection_id)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@router.post("/schedules/{schedule_id}/run", status_code=202)
def run_schedule(schedule_id: str, settings: Config):
    if not ResearchSchedules(settings).run_now(schedule_id):
        raise HTTPException(404, "Schedule not found")
    return {"queued": schedule_id}


@router.delete("/schedules/{schedule_id}")
def cancel_schedule(schedule_id: str, settings: Config):
    cancelled = ResearchSchedules(settings).cancel(schedule_id)
    if cancelled is None:
        raise HTTPException(404, "Schedule not found")
    return cancelled


@router.get("")
def reports(settings: Config, limit: int = Query(30, ge=1, le=200)):
    """Recent research runs, newest first, for the report panel's list."""
    with connect(settings.sqlite_db_path) as connection:
        rows = connection.execute(
            "SELECT r.task_id, r.question, r.depth, r.stage, r.created_at, t.status, t.conversation_id "
            "FROM research_runs r JOIN tasks t ON t.id = r.task_id ORDER BY r.created_at DESC LIMIT ?", (limit,)).fetchall()
    result = []
    for row in rows:
        answer = _report_payload(settings.sqlite_db_path, row["task_id"])
        result.append(dict(task_id=row["task_id"], question=row["question"], depth=row["depth"], stage=row["stage"],
                           status=row["status"], conversation_id=row["conversation_id"], created_at=row["created_at"],
                           report_status=answer.get("report_status") if answer else None, has_report=bool(answer)))
    return result


def _report_payload(db_path, task_id):
    """The research's final report answer (not an answer to one of its questions)."""
    with connect(db_path) as connection:
        row = connection.execute(
            "SELECT payload_json FROM task_events WHERE task_id=? AND kind='answer' "
            "AND json_extract(payload_json, '$.ask_seq') IS NULL AND json_extract(payload_json, '$.text') IS NOT NULL "
            "ORDER BY seq DESC LIMIT 1", (task_id,)).fetchone()
    return json.loads(row["payload_json"]) if row else None


REPORT_FILES = {"pdf": ("pdf", "application/pdf", "report.pdf"),
                "markdown": ("report", "text/markdown; charset=utf-8", "report.md"),
                "evidence": ("evidence", "text/markdown; charset=utf-8", "evidence.md"),
                "typst": ("typst", "text/plain; charset=utf-8", "report.typ")}


def _export_path(settings, payload, kind):
    """An exported file of the report, only from inside the workspace's reports folder."""
    raw = ((payload or {}).get("exports") or {}).get(REPORT_FILES[kind][0])
    if not raw:
        return None
    root = (settings.assistant_workspace / "reports").resolve()
    path = Path(raw).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    return path


@router.get("/{task_id}/report")
def report(task_id: str, settings: Config):
    run = _store(settings, task_id).get(task_id)
    payload = _report_payload(settings.sqlite_db_path, task_id)
    if payload is None:
        raise HTTPException(404, "Report not ready")
    files = {kind: _export_path(settings, payload, kind) is not None for kind in REPORT_FILES}
    folder = _export_path(settings, payload, "markdown")
    return dict(task_id=task_id, question=run["question"], depth=run["depth"], created_at=run["created_at"],
                text=payload["text"], sources=payload.get("sources") or [], report_status=payload.get("report_status"),
                report_reason=payload.get("report_reason"), pdf_status=payload.get("pdf_status"),
                pdf_reason=payload.get("pdf_reason"), files=files, folder=str(folder.parent) if folder else None)


@router.get("/{task_id}/report/{kind}")
def report_file(task_id: str, kind: Literal["pdf", "markdown", "evidence", "typst"], settings: Config, download: bool = False):
    _store(settings, task_id)
    path = _export_path(settings, _report_payload(settings.sqlite_db_path, task_id), kind)
    if path is None:
        raise HTTPException(404, "Report file not found")
    _, media_type, name = REPORT_FILES[kind]
    return FileResponse(path, media_type=media_type, filename=name,
                        content_disposition_type="attachment" if download else "inline")


@router.get("/{task_id}")
def get(task_id: str, settings: Config):
    store = _store(settings, task_id)
    run = store.get(task_id)
    return {**{key: run[key] for key in ("stage", "stage_detail", "depth", "brief", "round", "usage", "budget", "stop_reason")},
            "subquestions": [{k: q[k] for k in ("id", "idx", "text", "angle", "source_hints", "status", "origin", "round_added")}
                             for q in store.subquestions(task_id)], "counts": store.counts(task_id)}


@router.get("/{task_id}/sources")
def sources(task_id: str, settings: Config):
    return [{k: s[k] for k in ("id", "label", "title", "url", "domain", "kind", "status", "published", "content_status", "acquisition", "coverage", "processing")}
            for s in _store(settings, task_id).sources(task_id)]


@router.get("/{task_id}/cards")
def cards(task_id: str, settings: Config, subq_id: str | None = None):
    return _store(settings, task_id).cards(task_id, subq_id)


@router.post("/{task_id}/plan")
def plan(task_id: str, body: ApprovePlan, settings: Config):
    store = _store(settings, task_id)
    # Edits, approval answer and the transition share the lock. A competing
    # cancel/approval cannot wake a worker with only half the edited plan.
    with connect(store.db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        run = connection.execute("SELECT * FROM research_runs WHERE task_id=?", (task_id,)).fetchone()
        task = connection.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        ask = connection.execute("SELECT * FROM task_events WHERE task_id=? AND kind='ask' "
            "AND json_extract(payload_json,'$.step_id')='research_plan' ORDER BY seq DESC LIMIT 1", (task_id,)).fetchone()
        if run["stage"] != "awaiting_approval" or task["status"] != "waiting_user" or not ask:
            raise HTTPException(409, "Research plan is not awaiting approval")
        depth = body.depth or run["depth"]
        brief = json.loads(run["brief_json"])
        old = list(connection.execute("SELECT * FROM research_subquestions WHERE task_id=? ORDER BY idx", (task_id,)))
        questions = [q.model_dump() for q in body.subquestions] if body.subquestions is not None else None
        if questions is not None:
            if len(questions) > DEPTHS[depth]["subq"][1]:
                raise HTTPException(422, "Too many subquestions for this depth")
            # Below the depth's minimum is allowed: the user may narrow the plan.
            connection.execute("DELETE FROM research_subquestions WHERE task_id=?", (task_id,))
            for idx, q in enumerate(questions):
                previous = next((x for x in old if x["text"] == q["text"] and x["angle"] == q["angle"]), None)
                # An edited question keeps the hints of the question it replaced
                # (same position, same angle) unless the user gave new ones.
                inherited = previous or (old[idx] if idx < len(old) and old[idx]["angle"] == q["angle"] else None)
                if q["source_hints"] is None:
                    q["source_hints"] = json.loads(inherited["source_hints_json"]) if inherited else ["web"]
                store._insert_subq(connection, task_id, idx, q, previous["origin"] if previous else "user", 0)
            brief["subquestions"] = questions
        now = utc_now()
        connection.execute("UPDATE research_runs SET depth=?,budget_json=?,brief_json=?,updated_at=? WHERE task_id=?",
                           (depth, _json(DEPTHS[depth]), _json(brief), now, task_id))
        budget = dict(max_seconds=DEPTHS[depth]["seconds"], max_steps=1000, max_tool_calls=1000)
        connection.execute("UPDATE tasks SET budget_json=?,status='running',updated_at=? WHERE id=?", (_json(budget), now, task_id))
        _append_event(connection, task_id, "answer", {"ask_seq": ask["seq"], "text": "Huỷ" if body.action == "cancel" else "Bắt đầu"}, now)
        _append_event(connection, task_id, "status", {"from": "waiting_user", "to": "running"}, now)
    from app.services.task_wakeup import TASK_WORKER_WAKEUP
    TASK_WORKER_WAKEUP.wake()
    return {"task_id": task_id}


@router.post("/{task_id}/finish")
def finish(task_id: str, settings: Config):
    store = _store(settings, task_id)
    # Only a run that is gathering evidence can be cut short; an armed flag in
    # an earlier stage would end the research with no evidence once approved.
    if store.get(task_id)["stage"] != "research":
        raise HTTPException(409, "Research is not gathering evidence")
    store.update(task_id, user_finish=True)
    from app.services.task_wakeup import TASK_WORKER_WAKEUP
    TASK_WORKER_WAKEUP.wake()
    return {"task_id": task_id}


@router.get("/{task_id}/assets/{asset_id}")
def retained_asset(task_id: str, asset_id: str, settings: Config):
    store = _store(settings, task_id)
    asset = next((a for a in store.assets(task_id) if a["id"] == asset_id), None)
    if not asset or asset["promotion_state"] != "complete" or not asset["retained_path"]:
        raise HTTPException(404, "Retained figure not found")
    try:
        folder = owned_path(settings.data_dir, "research_kept", task_id)
        path = owned_path(folder, Path(asset["retained_path"]).name)
    except ValueError:
        raise HTTPException(404, "Retained figure not found") from None
    if not path.is_file():
        raise HTTPException(404, "Retained figure not found")
    return FileResponse(path)
