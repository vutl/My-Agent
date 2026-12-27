"""Scheduled research through agent_harness.core timers: a due timer starts one real research task."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import os
import threading
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from agent_harness.core import EventStore, Worker
from app.api.research import router as research_router
from app.core.config import Settings, get_settings
from app.db.sqlite import init_db
from app.services import research_schedule
from app.services.reminders import ReminderStore
from app.services.research import ResearchStore
from app.services.research_schedule import EVENT_KIND, ResearchSchedules
from app.services.tasks import TaskStore
from app.tools import reminders as reminder_tools
from app.tools.registry import ToolContext


class Clock:
    def __init__(self):
        self.now = time.time()

    def __call__(self):
        return self.now


@pytest.fixture
def settings(tmp_path):
    settings = Settings(data_dir=tmp_path, assistant_workspace=tmp_path / "workspace")
    init_db(settings.sqlite_db_path)
    return settings


def test_a_due_schedule_starts_one_auto_approved_research_task(settings):
    clock = Clock()
    schedules = ResearchSchedules(settings, EventStore(settings.sqlite_db_path, clock=clock))
    schedule = schedules.add("  GNN   traffic forecasting ", every="weekly")
    assert schedule["question"] == "GNN traffic forecasting" and schedule["depth"] == "quick"
    worker = schedules.worker()
    assert worker.tick() is False                                                    # not due yet

    clock.now += 3 * 7 * 86400                                                       # the Mac slept three weeks
    assert worker.tick() is True
    assert worker.tick() is False                                                    # missed weeks run once
    [task] = [t for t in TaskStore(settings.sqlite_db_path).list() if t.kind == "research"]
    assert task.goal == "GNN traffic forecasting" and task.status == "running"       # the task worker takes it
    run = ResearchStore(settings.sqlite_db_path, settings.data_dir).get(task.id)
    assert run["depth"] == "quick" and run["auto_approve"]
    [note] = ReminderStore(settings.sqlite_db_path).unread()
    assert note["kind"] == "research" and note["id"].endswith(task.id) and "GNN traffic" in note["body"]
    assert schedules.list()[0]["id"] == schedule["id"]                               # still repeating


def test_schedules_live_in_the_backed_up_app_database(settings):
    ResearchSchedules(settings).add("RAG evaluation", every="daily")
    timers = EventStore(settings.sqlite_db_path).timers()
    assert [t["event_kind"] for t in timers] == [EVENT_KIND]


def test_validation_cancel_by_prefix_and_run_now(settings, monkeypatch):
    schedules = ResearchSchedules(settings)
    for bad in ({"question": " "}, {"question": "x", "every": "hourly"}, {"question": "x", "depth": "huge"}):
        with pytest.raises(ValueError):
            schedules.add(bad.pop("question"), **bad)
    first = schedules.add("topic one")
    second = schedules.add("topic two")
    # Random ids can share their first characters: take the shortest prefix that names only the first.
    ids = [s["id"].removeprefix("research-") for s in (first, second)]
    prefix = ids[0][:max(4, len(os.path.commonprefix(ids)) + 1)]
    started = []
    monkeypatch.setattr(research_schedule, "start_research", lambda **kw: started.append(kw) or "task-1")
    assert schedules.run_now(first["id"]) and not schedules.run_now("research-missing")
    assert schedules.worker().tick() and started[0]["question"] == "topic one" and started[0]["auto_approve"]
    assert schedules.cancel("") is None
    assert schedules.cancel(prefix)["question"] == "topic one"
    assert [s["question"] for s in schedules.list()] == ["topic two"]


def test_a_failing_start_is_retried_then_reported(settings, monkeypatch):
    clock = Clock()
    store = EventStore(settings.sqlite_db_path, clock=clock)
    schedules = ResearchSchedules(settings, store)
    schedules.run_now(schedules.add("topic")["id"])

    def broken(**_):
        raise RuntimeError("database is locked")
    monkeypatch.setattr(research_schedule, "start_research", broken)
    worker = schedules.worker()
    for _ in range(3):
        assert worker.tick()
        clock.now += 301
    assert store.notifications()[0]["title"] == f"{EVENT_KIND} gave up"


def test_the_api_adds_lists_runs_and_cancels(settings, monkeypatch):
    app = FastAPI()
    app.include_router(research_router)
    app.dependency_overrides[get_settings] = lambda: settings
    start = (datetime.now() + timedelta(days=1)).replace(microsecond=0)
    with TestClient(app) as http:
        created = http.post("/research/schedules", json={"question": "GLP-1 and MASLD", "every": "weekly",
                                                         "start": start.isoformat()})
        assert created.status_code == 201
        schedule = created.json()
        assert schedule["next_run"].startswith(start.isoformat()[:16])
        assert http.post("/research/schedules", json={"question": "x", "every": "hourly"}).status_code == 422
        assert [s["id"] for s in http.get("/research/schedules").json()] == [schedule["id"]]
        assert http.post(f"/research/schedules/{schedule['id']}/run").status_code == 202
        assert http.post("/research/schedules/research-nope/run").status_code == 404
        assert http.delete(f"/research/schedules/{schedule['id']}").status_code == 200
        assert http.delete(f"/research/schedules/{schedule['id']}").status_code == 404
        assert http.get("/research/schedules").json() == []


def test_chat_tools_schedule_list_and_cancel(settings):
    context = ToolContext(run_id="r", conversation_id="c", workspace=settings.assistant_workspace, settings=settings)
    first_run = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT09:00")
    made = asyncio.run(reminder_tools.schedule_research(
        {"question": "UAV semantic communication", "every": "weekly", "first_run": first_run}, context))
    assert made.ok and "research-" in made.content and "research-" not in made.summary
    past = asyncio.run(reminder_tools.schedule_research({"question": "x", "first_run": "2020-01-01T09:00"}, context))
    assert not past.ok
    listing = asyncio.run(reminder_tools.list_research_schedules({}, context))
    assert "UAV semantic communication" in listing.content and "hằng tuần" in listing.content
    schedule_id = listing.content.split(":")[0]
    assert asyncio.run(reminder_tools.cancel_research_schedule({"id": schedule_id}, context)).ok
    assert "No scheduled" in asyncio.run(reminder_tools.list_research_schedules({}, context)).content


def test_the_server_worker_stops_promptly(settings, monkeypatch):
    napping, nap = threading.Event(), Worker.nap

    def observed(self, **kwargs):
        napping.set()
        nap(self, **kwargs)

    monkeypatch.setattr(Worker, "nap", observed)

    async def main():
        stop = asyncio.Event()
        task = asyncio.create_task(research_schedule.research_schedule_worker(settings, stop))
        assert await asyncio.to_thread(napping.wait, 30)
        stop.set()
        await asyncio.wait_for(task, 15)  # Half of the 30 s nap that the stop must interrupt.

    asyncio.run(main())
    assert threading.active_count() < 50


def test_file_backup_runs_on_the_same_worker_only_when_enabled(settings, tmp_path, monkeypatch):
    from app.services import file_backup

    store = EventStore(settings.sqlite_db_path)
    file_backup.schedule(store, first_in=0)
    script = tmp_path / "backup.sh"
    script.write_text("echo 'copied 3 files'\n")
    ok = ResearchSchedules(settings, store).worker({file_backup.EVENT_KIND: lambda events: file_backup.run_backup(
        events, script=script)})
    assert ok.tick() and store.events(status="done")[0]["result"] == "copied 3 files"
    script.write_text("echo 'no network' >&2; exit 3\n")
    with pytest.raises(RuntimeError, match="exited 3: no network"):
        file_backup.run_backup([], script=script)

    async def main():                                                               # disabled: timer removed
        stop = asyncio.Event()
        task = asyncio.create_task(research_schedule.research_schedule_worker(settings, stop))
        await asyncio.sleep(0.2)
        stop.set()
        await asyncio.wait_for(task, 30)

    assert settings.file_backup_enabled is False
    asyncio.run(main())
    assert store.timer(file_backup.TIMER) is None
