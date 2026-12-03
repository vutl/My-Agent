"""Reminder tools: create, list and cancel reminders (local time), and recurring research runs."""

from __future__ import annotations

from typing import Any

from app.services.reminders import REPEATS, ReminderStore, parse_local, utc_now
from app.tools.registry import Tool, ToolContext, ToolResult


def _store(context: ToolContext) -> ReminderStore:
    return ReminderStore(context.settings.sqlite_db_path)


def _when(reminder) -> str:
    local = reminder.due_at.astimezone()
    repeat = {"daily": " (hằng ngày)", "weekdays": " (thứ 2–6)", "weekly": " (hằng tuần)"}.get(reminder.repeat, "")
    return f"{local:%H:%M %d/%m}{repeat}"


async def create_reminder(arguments: dict[str, Any], context: ToolContext) -> ToolResult:
    text = " ".join(str(arguments.get("text") or "").split())[:300]
    if not text:
        return ToolResult(content="Missing reminder text.", summary="Thiếu nội dung nhắc", ok=False)
    try:
        due = parse_local(str(arguments.get("when") or ""))
    except ValueError:
        return ToolResult(content="'when' must be an ISO date-time like 2026-10-23T15:00.",
                          summary="Thời điểm không hợp lệ", ok=False)
    repeat = str(arguments.get("repeat") or "none")
    if repeat not in REPEATS:
        repeat = "none"
    if due <= utc_now() and repeat == "none":
        return ToolResult(content="That time is already past.", summary="Thời điểm đã qua", ok=False)
    reminder = _store(context).create(text=text, due_at=due, repeat=repeat, conversation_id=context.conversation_id)
    return ToolResult(content=f"Reminder set (id for cancelling, never show it to the user): {reminder.describe()}",
                      summary=f"Nhắc lúc {_when(reminder)} — {reminder.text}")


async def list_reminders(arguments: dict[str, Any], context: ToolContext) -> ToolResult:
    reminders = _store(context).pending()
    listing = "\n".join(reminder.describe() for reminder in reminders) or "No pending reminders."
    return ToolResult(content=listing, summary=f"{len(reminders)} lời nhắc đang chờ")


async def cancel_reminder(arguments: dict[str, Any], context: ToolContext) -> ToolResult:
    reminder = _store(context).cancel(str(arguments.get("id") or ""))
    if reminder is None:
        return ToolResult(content="No single pending reminder matches that id (use list_reminders).",
                          summary="Không tìm thấy lời nhắc", ok=False)
    return ToolResult(content=f"Cancelled: {reminder.describe()}", summary=f"Đã hủy nhắc: {reminder.text[:60]}")


CREATE_REMINDER = Tool(
    group="reminders",
    name="create_reminder",
    description=(
        "Set a reminder. 'when' is an ISO date-time in the user's local time (e.g. 2026-10-23T15:00), "
        "computed from today's date and time; repeat: none | daily | weekdays | weekly. At that time Aya "
        "notifies the user (macOS notification, in the app, Telegram when connected). Never show reminder ids "
        "to the user; use them only to cancel."
    ),
    parameters={
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "The thing to do, short (e.g. 'Uống nước'), without "
                     "filler like 'nhé' or 'lần nữa'."},
            "when": {"type": "string"},
            "repeat": {"type": "string", "enum": list(REPEATS)},
        },
        "required": ["text", "when"],
    },
    handler=create_reminder,
    label="Đặt lời nhắc",
)
LIST_REMINDERS = Tool(group="reminders", name="list_reminders", description="List pending reminders with their ids.",
                      parameters={"type": "object", "properties": {}}, handler=list_reminders, label="Xem lời nhắc")
CANCEL_REMINDER = Tool(
    group="reminders",
    name="cancel_reminder", description="Cancel a pending reminder by its id (the first 8 characters suffice).",
    parameters={"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
    handler=cancel_reminder, label="Hủy lời nhắc",
)



def _schedules(context: ToolContext):
    # Imported here: app.services.research imports app.tools, so a module-level import would be circular.
    from app.services.research_schedule import ResearchSchedules

    return ResearchSchedules(context.settings)


def _schedule_line(schedule) -> str:
    every = {"daily": "hằng ngày", "weekly": "hằng tuần"}[schedule["every"]]
    when = schedule["next_run"].replace("T", " ")[:16]
    return f"{schedule['id']}: {schedule['question']} ({every}, lần tới {when}, depth {schedule['depth']})"


async def schedule_research(arguments: dict[str, Any], context: ToolContext) -> ToolResult:
    question = " ".join(str(arguments.get("question") or "").split())[:2000]
    if not question:
        return ToolResult(content="Missing research question.", summary="Thiếu câu hỏi research", ok=False)
    every = str(arguments.get("every") or "weekly")
    start = None
    if arguments.get("first_run"):
        try:
            start = parse_local(str(arguments["first_run"]))
        except ValueError:
            return ToolResult(content="'first_run' must be an ISO date-time like 2026-12-08T09:00.",
                              summary="Thời điểm không hợp lệ", ok=False)
        if start <= utc_now():
            return ToolResult(content="'first_run' is already past.", summary="Thời điểm đã qua", ok=False)
    try:
        schedule = _schedules(context).add(question, every=every, start=start,
                                           depth=str(arguments.get("depth") or "quick"))
    except ValueError as error:
        return ToolResult(content=str(error), summary="Không đặt được lịch research", ok=False)
    return ToolResult(content=f"Research scheduled (id for cancelling, never show it to the user): "
                              f"{_schedule_line(schedule)}",
                      summary=f"Research định kỳ: {schedule['question'][:60]}")


async def list_research_schedules(arguments: dict[str, Any], context: ToolContext) -> ToolResult:
    schedules = _schedules(context).list()
    listing = "\n".join(_schedule_line(s) for s in schedules) or "No scheduled research."
    return ToolResult(content=listing, summary=f"{len(schedules)} lịch research")


async def cancel_research_schedule(arguments: dict[str, Any], context: ToolContext) -> ToolResult:
    schedule = _schedules(context).cancel(str(arguments.get("id") or ""))
    if schedule is None:
        return ToolResult(content="No single schedule matches that id (use list_research_schedules).",
                          summary="Không tìm thấy lịch research", ok=False)
    return ToolResult(content=f"Cancelled: {_schedule_line(schedule)}",
                      summary=f"Đã hủy research định kỳ: {schedule['question'][:60]}")


SCHEDULE_RESEARCH = Tool(
    group="reminders",
    name="schedule_research",
    description=(
        "Run a web research report on a topic again and again (daily or weekly), e.g. 'mỗi tuần research về X'. "
        "Each run searches the web and papers, writes a report and notifies the user when it is done. "
        "Every run is a fresh report on the question as written: it does not know earlier runs, so do not "
        "promise to skip papers already reported. "
        "first_run: optional ISO date-time in the user's local time; default is one period from now. "
        "depth: quick (default, cheapest) | standard | deep; use more only when the user asks. "
        "Never show schedule ids to the user; use them only to cancel."
    ),
    parameters={
        "type": "object",
        "properties": {
            "question": {"type": "string", "description": "The research question, in the user's words."},
            "every": {"type": "string", "enum": ["daily", "weekly"]},
            "first_run": {"type": "string"},
            "depth": {"type": "string", "enum": ["quick", "standard", "deep"]},
        },
        "required": ["question"],
    },
    handler=schedule_research,
    label="Đặt research định kỳ",
)
LIST_RESEARCH_SCHEDULES = Tool(
    group="reminders", name="list_research_schedules", description="List recurring research schedules with their ids.",
    parameters={"type": "object", "properties": {}}, handler=list_research_schedules, label="Xem lịch research",
)
CANCEL_RESEARCH_SCHEDULE = Tool(
    group="reminders", name="cancel_research_schedule",
    description="Stop a recurring research schedule by its id (the first characters after 'research-' suffice).",
    parameters={"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
    handler=cancel_research_schedule, label="Hủy research định kỳ",
)

REMINDER_TOOLS = (CREATE_REMINDER, LIST_REMINDERS, CANCEL_REMINDER, SCHEDULE_RESEARCH, LIST_RESEARCH_SCHEDULES,
                  CANCEL_RESEARCH_SCHEDULE)
