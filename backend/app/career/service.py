"""Career service: what the API and the chat tool call (profile, master CV, tailored CVs)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.career.profile import Profile, load_profile
from app.career.render import CVPlan, render
from app.career.tailor import TailorError, diff_against_master, tailor


class CareerError(RuntimeError):
    pass


def applications_root(settings) -> Path:
    """Generated CVs are files Aya made for the user: ~/Aya/career/applications/<company--title>/<time>/."""
    return Path(settings.assistant_workspace).expanduser() / "career" / "applications"


def profile_or_error(settings) -> Profile:
    profile = load_profile(settings.data_dir)
    if profile is None:
        raise CareerError("No career profile yet: import a CV first (data/career/profile.json).")
    return profile


def profile_summary(profile: Profile) -> dict[str, Any]:
    facts = profile.facts(usable_only=False)
    return dict(name=profile.identity.name, headline=profile.identity.headline,
                usable_facts=sum(f.usable for f in facts.values()),
                suggested_facts=sum(not f.usable for f in facts.values()),
                jobs=[f"{j.org} ({j.start} - {j.end})" for j in profile.experience],
                questions=[q.text for q in profile.questions])


def master_pdf(settings) -> Path:
    return Path(settings.assistant_workspace).expanduser() / "career" / "master" / "resume.pdf"


def render_master(settings) -> dict[str, Any]:
    profile = profile_or_error(settings)
    rendered = render(profile, CVPlan(), master_pdf(settings).parent)
    return dict(pdf=str(rendered.pdf), pages=rendered.pages, trimmed=rendered.trimmed)


async def fetch_job_text(url: str, context) -> str:
    from app.tools.web import fetch_document

    document = await fetch_document(url, context=context)
    return (document.title + "\n\n" + document.text).strip()


async def tailor_cv(settings, *, job_text: str = "", job_url: str = "", context=None, client=None) -> dict[str, Any]:
    profile = profile_or_error(settings)
    if not job_text and job_url:
        if context is None:
            from app.tools.registry import ToolContext

            context = ToolContext(run_id="career", conversation_id="career",
                                  workspace=Path(settings.assistant_workspace).expanduser(), settings=settings)
        job_text = await fetch_job_text(job_url, context)
    if client is None:
        from app.llm.openai_client import get_llm_client

        client = get_llm_client(provider=settings.llm_provider, ollama_host=settings.ollama_host,
                                openai_api_base=settings.openai_api_base, openai_api_key=settings.openai_api_key,
                                timeout_seconds=settings.request_timeout_seconds)
    try:
        result = await tailor(profile=profile, job_text=job_text, job_url=job_url, client=client,
                              plan_model=settings.default_model, analyze_model=settings.router_model,
                              out_root=applications_root(settings))
    except TailorError as exc:
        raise CareerError(str(exc)) from exc
    except Exception as exc:
        from app.llm.ollama_client import OllamaError

        if isinstance(exc, OllamaError):
            raise CareerError("the model gateway (9router) is unreachable or failed; try again") from exc
        raise
    analysis = result.job["analysis"]
    return dict(directory=str(result.directory), pdf=str(result.rendered.pdf), pages=result.rendered.pages,
                job=dict(title=analysis.get("title", ""), company=analysis.get("company", ""), url=job_url,
                         must_have=analysis.get("must_have", [])),
                notes=result.report.get("notes", ""), changes=diff_against_master(profile, result.plan),
                rejected=len(result.report["rejected"]), reverted=len(result.report["reverted"]),
                dropped_skills=result.report["dropped_skills"], trimmed=result.report.get("trimmed_to_fit", []),
                questions=[q.text for q in profile.questions])


def list_documents(settings) -> list[dict[str, Any]]:
    root = applications_root(settings)
    documents = []
    for meta_path in sorted(root.glob("*/*/meta.json"), reverse=True):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        analysis = meta.get("job", {}).get("analysis", {})
        documents.append(dict(id=f"{meta_path.parent.parent.name}/{meta_path.parent.name}",
                              title=analysis.get("title", ""), company=analysis.get("company", ""),
                              url=meta.get("job", {}).get("url", ""), created_at=meta.get("created_at"),
                              pages=meta.get("pages"), pdf_sha256=meta.get("pdf_sha256")))
    return documents


def document_pdf(settings, document_id: str) -> Path:
    root = applications_root(settings).resolve()
    path = (root / document_id / "resume.pdf").resolve()
    if not path.is_relative_to(root) or document_id.count("/") != 1 or not path.is_file():
        raise CareerError("unknown document")
    return path
