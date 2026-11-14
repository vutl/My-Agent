"""R3 application service: retained evidence -> reviewed synthesis -> atomic files.

The research runner supplies its budgeted call and owner check; this service
never constructs an alternate model client, touches library indexes or deletes
source scratch. It is intentionally separate from the interim writer.
"""
from dataclasses import dataclass
import hashlib

from app.agents.research_report_render import render
from app.agents.research_synthesis import (
    VERSION, Synthesis, SynthesisBudgetExceeded, SynthesisContractError, fingerprint, synthesize,
)
from app.services.research_report_files import ReportFiles, export_report
from app.services.research_report_state import ReportCheckpoint


@dataclass
class ResearchReport:
    text: str
    evidence: str
    status: str
    files: ReportFiles
    sources: list[dict]
    used_card_ids: set[str]
    rejected: list[dict]
    retained_asset_ids: set[str]


async def build_report(*, task_id, store, workspace, model_policy, max_sections, call, check):
    check()
    run = store.get(task_id)
    cards = store.cards(task_id)
    sources = store.sources(task_id)
    available = {s["id"]: s for s in sources if s["status"] == "read" and s["label"]}
    cards = [card for card in cards if card["source_id"] in available]
    checkpoint = ReportCheckpoint(store.db_path, task_id, fingerprint(model_policy))
    try:
        result = await synthesize(question=run["question"], language=run["language"], cards=cards,
            sources=available, max_sections=max_sections, call=call, checkpoint=checkpoint, check=check)
    except (SynthesisContractError, SynthesisBudgetExceeded) as exc:
        # A malformed outline/review is not a verified answer. This is visible
        # abstention, not a hidden model fallback or an unreviewed card dump.
        result = Synthesis([], [], [dict(id="report", reason=type(exc).__name__)], "partial")
    subquestions = store.subquestions(task_id)
    if any(q["status"] != "covered" for q in subquestions):
        result.status = "partial"
    check()
    _, _, used = render(run=run, result=result, cards=cards, sources=sources, subquestions=subquestions)
    images, assets = {}, {}
    wanted = {p["asset_id"] for card in cards if card["id"] in used for p in card.get("provenance", []) if p.get("asset_id")}
    for asset in store.assets(task_id) if wanted and hasattr(store, "assets") else []:
        if (asset["id"] not in wanted or not asset.get("image_path")
                or asset.get("metadata", {}).get("quality_status") == "rejected"):
            continue
        check()
        path = store.promote_asset(task_id, asset["id"])
        if path is not None:
            data = path.read_bytes()
            if len(data) > 30 * 1024 * 1024:
                raise ValueError("Retained report image exceeds file limit")
            name = hashlib.sha256(data).hexdigest() + path.suffix.lower()
            assets[name] = data
            images[asset["id"]] = "assets/" + name
    if wanted - images.keys():
        result.status = "partial"
        result.rejected.append(dict(id="report_images", reason="cited_image_unavailable",
                                    asset_ids=sorted(wanted - images.keys())))
    text, evidence, used = render(run=run, result=result, cards=cards, sources=sources,
                                 subquestions=subquestions, images=images)
    check()
    provenance = dict(synthesis_version=VERSION,
        policy_sha256=fingerprint(model_policy), evidence_sha256=fingerprint(cards),
        model=model_policy.get("model") if isinstance(model_policy, dict) else None,
        used_card_ids=sorted(used), retained_asset_ids=sorted(images))
    revision = fingerprint(dict(report=text, evidence=evidence, status=result.status,
                                provenance=provenance, assets=sorted(assets)))
    files = export_report(workspace=workspace, task_id=task_id, report=text, evidence=evidence,
        status=result.status, assets=assets, provenance=provenance, revision=revision)
    # The portable Markdown and the app view use different image roots. Keep
    # filesystem links in the export, API links in the delivered chat report.
    for asset_id, relative in images.items():
        text = text.replace(f"]({relative})", f"](/research/{task_id}/assets/{asset_id})")
    cited = {c["source_id"] for c in cards if c["id"] in used}
    return ResearchReport(text, evidence, result.status, files,
        [dict(id=s["label"], title=s["title"], url=s["url"]) for s in sources if s["id"] in cited], used,
        result.rejected, set(images))
