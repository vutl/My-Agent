"""Scheduled research: recurring research runs driven by agent_harness.core timers.

The harness core owns *when* (timers in SQLite, a worker that turns due timers into events,
retries, give-up notices); Aya owns *what* (``start_research``). The timer tables live in Aya's
own database, so they are backed up with it. A schedule only starts a run: the task worker
executes it and delivers the finished report like any other research run.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
import logging
import threading
import uuid
from typing import Any

from agent_harness.core import Event, EventStore, Worker

from app.services.reminders import ReminderStore
from app.services.research import DEPTHS, start_research

logger = logging.getLogger(__name__)

EVENT_KIND = "research.scheduled"
PERIODS = {"daily": 86400, "weekly": 7 * 86400}
PREFIX = "research-"
# Scheduled runs nobody is watching: the cheapest depth unless the user asks for more.
DEFAULT_DEPTH = "quick"


class ResearchSchedules:
    def __init__(self, settings, store: EventStore | None = None) -> None:
        self.settings = settings
        self.store = store or EventStore(settings.sqlite_db_path)

    def add(self, question: str, *, every: str = "weekly", start: datetime | None = None,
            depth: str = DEFAULT_DEPTH, collection_id: str | None = None) -> dict[str, Any]:
        question = " ".join(question.split())
        if not question:
            raise ValueError("question must not be blank")
        if every not in PERIODS:
            raise ValueError(f"every must be one of {', '.join(PERIODS)}")
        if depth not in DEPTHS:
            raise ValueError(f"depth must be one of {', '.join(DEPTHS)}")
        name = PREFIX + uuid.uuid4().hex[:8]
        payload = {"question": question, "depth": depth, "every": every, "collection_id": collection_id}
        self.store.schedule(name, EVENT_KIND, payload, every=PERIODS[every],
                            start=start.timestamp() if start else None, session=name)
        return self.get(name)

    def get(self, name: str) -> dict[str, Any] | None:
        timer = self.store.timer(name)
        return _describe(timer) if timer and timer["event_kind"] == EVENT_KIND else None

    def list(self) -> list[dict[str, Any]]:
        return [_describe(t) for t in self.store.timers() if t["event_kind"] == EVENT_KIND]

    def cancel(self, name_or_prefix: str) -> dict[str, Any] | None:
        """Cancel by id (the first characters after ``research-`` suffice when they match one schedule)."""
        key = name_or_prefix.strip().removeprefix(PREFIX)
        matches = [s for s in self.list() if key and s["id"].removeprefix(PREFIX).startswith(key)]
        if len(matches) != 1:
            return None
        self.store.cancel_timer(matches[0]["id"])
        return matches[0]

    def run_now(self, name: str) -> bool:
        """Queue one run of a schedule at once (its timer keeps its own times)."""
        schedule = self.get(name)
        if schedule is None:
            return False
        self.store.put(EVENT_KIND, {k: schedule[k] for k in ("question", "depth", "every", "collection_id")},
                       session=name)
        return True

    def handle(self, events: list[Event]) -> str:
        """Start one research run for a batch (missed runs of the same schedule start one run, not many)."""
        payload = events[-1].payload
        task_id = start_research(question=payload["question"], settings=self.settings, depth=payload["depth"],
                                 auto_approve=True, collection_id=payload.get("collection_id"))
        ReminderStore(self.settings.sqlite_db_path).notify(
            kind="research", title="Aya", body=f"Aya bắt đầu research định kỳ: {payload['question']}",
            ref_id=task_id, notification_id=f"schedule:{events[-1].session}:{task_id}")
        logger.info("scheduled_research_started schedule=%s task_id=%s", events[-1].session, task_id)
        return task_id

    def worker(self, extra: dict[str, Any] | None = None) -> Worker:
        return Worker(self.store, {EVENT_KIND: self.handle, **(extra or {})},
                      log=lambda line: logger.warning("background_worker %s", line))


def _describe(timer: dict[str, Any]) -> dict[str, Any]:
    payload = timer["payload"]
    return {"id": timer["name"], "question": payload["question"], "depth": payload["depth"],
            "every": payload["every"], "collection_id": payload.get("collection_id"),
            "next_run": datetime.fromtimestamp(timer["next_due"]).astimezone().isoformat(timespec="minutes")}


async def research_schedule_worker(settings, stop: asyncio.Event) -> None:
    """Run the harness worker in a thread for the server's lifetime: scheduled research, file backups."""
    schedules = ResearchSchedules(settings)
    extra = {}
    if getattr(settings, "file_backup_enabled", False):
        from app.services import file_backup

        file_backup.schedule(schedules.store)
        extra[file_backup.EVENT_KIND] = file_backup.run_backup
    else:
        schedules.store.cancel_timer("backup-files")
    worker = schedules.worker(extra)
    halt = threading.Event()
    thread = asyncio.create_task(asyncio.to_thread(worker.run, halt, max_nap=30.0))
    try:
        await stop.wait()
    finally:
        halt.set()
        await thread
