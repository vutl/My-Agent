"""Career tools: tailor the CV to a job posting (link or pasted text)."""

from __future__ import annotations

from typing import Any

from app.tools.registry import Tool, ToolContext, ToolResult


async def tailor_cv(arguments: dict[str, Any], context: ToolContext) -> ToolResult:
    from app.career import service

    job_url = str(arguments.get("job_url") or "").strip()
    job_text = str(arguments.get("job_text") or "").strip()
    if not job_url and not job_text:
        return ToolResult(content="Give the job posting link or its full text.", summary="Thiếu job", ok=False)
    try:
        result = await service.tailor_cv(context.settings, job_text=job_text, job_url=job_url, context=context)
    except service.CareerError as exc:
        return ToolResult(content=f"Could not tailor the CV: {exc}", summary="Không sửa được CV", ok=False)
    lines = [f"Tailored CV for {result['job']['title']} at {result['job']['company']}: {result['pdf']} "
             f"({result['pages']} pages).", f"Emphasis: {result['notes']}"]
    lines += ["Changes from the master CV:"] + [f"- {c}" for c in result["changes"][:20]]
    if result["reverted"] or result["rejected"]:
        lines.append(f"{result['rejected']} proposed lines were rejected and {result['reverted']} rewordings reverted "
                     "because the profile facts do not support them.")
    if result["questions"]:
        lines.append("Open questions about the profile (ask the user once, briefly): " + " | ".join(result["questions"]))
    return ToolResult(content="\n".join(lines), summary=f"CV cho {result['job']['company'] or 'job'}: {result['pdf']}")


TAILOR_CV = Tool(
    group="career",
    name="tailor_cv",
    description=(
        "Make a CV tailored to one job posting from the user's verified career profile: give job_url (the posting "
        "page) or job_text (the full pasted description). It selects, orders and lightly rewords the user's own "
        "facts, never adds skills or numbers, saves a new PDF (the master CV is unchanged) and reports what changed."
    ),
    parameters={
        "type": "object",
        "properties": {"job_url": {"type": "string"}, "job_text": {"type": "string"}},
    },
    handler=tailor_cv,
    label="Sửa CV theo job",
)

CAREER_TOOLS = (TAILOR_CV,)
