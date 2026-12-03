"""R3 application service: retained evidence -> reviewed synthesis -> atomic files.

The research runner supplies its budgeted call and owner check; this service
never constructs an alternate model client, touches library indexes or deletes
source scratch. It is intentionally separate from the interim writer.
"""
from dataclasses import dataclass, field
import asyncio
import hashlib
import threading
import inspect
from pathlib import Path

from app.agents.research_report_render import RENDER_POLICY, render, render_typst, safe_source_url
from app.agents.research_synthesis import (
    VERSION, Synthesis, SynthesisBudgetExceeded, SynthesisContractError, fingerprint, synthesize,
)
from app.services.research_report_files import ReportFiles, prepare_report
from app.services.research_report_state import ReportCheckpoint
from app.agents.research_writer import write_report

# Aya's portrait for the report header (Live2D sample model Mao; see apps/desktop/public/live2d/LICENSE.md).
BRAND_PORTRAIT = Path(__file__).resolve().parents[1] / "assets" / "aya-portrait.png"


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
    reason: str | None = None
    coverage: dict = field(default_factory=dict)
    policy_version: str = VERSION

    def answer_payload(self, stop_reason):
        return dict(text=self.text, sources=self.sources, report_status=self.status,
                    report_reason=self.reason, stop_reason=stop_reason,
                    exports=dict(report=str(self.files.report), evidence=str(self.files.evidence), manifest=str(self.files.manifest),
                                 typst=str(self.files.typst) if self.files.typst else None,
                                 pdf=str(self.files.pdf) if self.files.pdf else None),
                    pdf_status=self.files.pdf_status, pdf_reason=self.files.pdf_reason,
                    used_card_ids=sorted(self.used_card_ids), retained_asset_ids=sorted(self.retained_asset_ids),
                    verification=dict(policy_version=self.policy_version, rejected=self.rejected, coverage=self.coverage))


FIGURE_CHECKS = 6


async def checked_figure(checkpoint, figure_check, asset):
    """The vision verdict on one figure, cached by image and caption (a rebuild does not ask again)."""
    key = fingerprint(["figure_complete_v1", asset.get("image_hash"), asset.get("caption")])
    found, verdict = checkpoint.lookup(key)
    if found:
        return verdict
    try:
        verdict = await figure_check(Path(asset["image_path"]), asset.get("caption"))
    except Exception as exc:      # vision unavailable: show the figure unchecked, as before
        return {"complete": None, "reason": f"check unavailable: {type(exc).__name__}"}
    verdict = {"complete": bool(verdict.get("complete")), "reason": str(verdict.get("reason") or "")[:300]}
    checkpoint.put(key, verdict)
    return verdict


async def build_report(*, task_id, store, workspace, model_policy, max_sections, call, check, allowance=None, reserve_calls=None, publish=None,
                       typst_binary="typst", pdf_timeout_seconds=20, deadline=None, figure_check=None,
                       figure_recrop=None):
    """``figure_check(path, caption)`` -> {complete, reason}: a vision look at each paper figure before it is
    shown. ``figure_recrop(asset)`` -> {image_path, image_hash, width, height} or None: the whole figure
    re-cropped from its PDF page. A cut-off figure is re-cropped and checked again; it is left out only when
    that fails too. Both optional; without a check figures are shown unchecked."""
    check()
    run = store.get(task_id)
    cards = store.cards(task_id)
    sources = store.sources(task_id)
    available = {s["id"]: s for s in sources if s["status"] == "read" and s["label"]}
    cards = [card for card in cards if card["source_id"] in available]
    checkpoint = ReportCheckpoint(store.db_path, task_id, fingerprint(model_policy))
    subquestions = store.subquestions(task_id)
    reason = None
    # Figures a report may reproduce: an extracted image with the paper's own caption.
    figure_assets = [dict(id=a["id"], source_id=a["source_id"], page=a.get("page"), caption=a.get("caption"),
                          width=a.get("metadata", {}).get("width"), height=a.get("metadata", {}).get("height"))
                     for a in (store.assets(task_id) if hasattr(store, "assets") else [])
                     if a.get("image_path") and a["source_id"] in available
                     and a.get("metadata", {}).get("quality_status") != "rejected"
                     and not a.get("metadata", {}).get("caption_alias_of")]
    try:
        result = await synthesize(question=run["question"], language=run["language"], cards=cards,
            sources=available, max_sections=max_sections, call=call, checkpoint=checkpoint, check=check,
            subquestions=subquestions, policy=allowance, reserve_calls=reserve_calls, figures=figure_assets)
    except (SynthesisContractError, SynthesisBudgetExceeded) as exc:
        reason = "allowance_exhausted" if isinstance(exc, SynthesisBudgetExceeded) else "contract_failure"
        result = Synthesis([], [], [dict(id="report", reason=reason)], "partial")
    if not any(s["blocks"] or s["tables"] for s in result.sections) and not result.overview:
        reason = reason or ("allowance_exhausted" if any("budget" in x["reason"] or "allowance" in x["reason"]
            for x in result.rejected) else "contract_failure" if result.rejected else "no_usable_reviewed_content")
        result = await write_report(task_id, store, structured=True, reason=reason)
    elif any(q["status"] != "covered" for q in subquestions):
        result.status = "partial"
    if result.status == "partial":
        reason = "incomplete_reviewed_coverage"
    result.coverage["collection"] = {q["id"]: q["status"] for q in subquestions}
    if allowance:
        result.coverage["allowance_limitations"] = list(allowance.limitations)
    check()
    _, _, used = render(run=run, result=result, cards=cards, sources=sources, subquestions=subquestions)
    images, assets, figures = {}, {}, {}
    wanted = {p["asset_id"] for card in cards if card["id"] in used for p in card.get("provenance", []) if p.get("asset_id")}
    placed = set()
    if "figures_selected" in result.coverage:
        # The visuals step judged which paper figures help the reader; the others stay text evidence only.
        wanted &= set(result.coverage["figures_selected"])
        # Figures it placed in a section by their caption (no card quotes them) are shown when available.
        placed = set(result.coverage.get("figure_sections", {})) - wanted
    checked = 0
    for asset in store.assets(task_id) if (wanted or placed) and hasattr(store, "assets") else []:
        if (asset["id"] not in wanted | placed or not asset.get("image_path")
                or asset.get("metadata", {}).get("quality_status") == "rejected"):
            continue
        check()
        # The figure's own caption (the visuals step cut off body text a parser ran into it).
        asset = {**asset, "caption": result.coverage.get("figure_captions", {}).get(asset["id"]) or asset.get("caption")}
        if figure_check is not None and checked < FIGURE_CHECKS:
            checked += 1
            verdict = await checked_figure(checkpoint, figure_check, asset)
            if verdict.get("complete") is False and figure_recrop is not None:
                # The parser cut it off: rebuild the whole figure from its page, then look again.
                recropped = await figure_recrop(asset)
                if recropped is not None:
                    again = await checked_figure(checkpoint, figure_check, {**asset, **recropped})
                    if again.get("complete") is True:
                        asset = {**store.replace_asset_image(task_id, asset["id"], recropped["image_path"],
                                                             width=recropped.get("width"), height=recropped.get("height")),
                                 "caption": asset["caption"]}
                        verdict = {**again, "recropped": True}
            result.coverage.setdefault("figure_checks", {})[asset["id"]] = verdict
            if verdict.get("complete") is False:
                wanted.discard(asset["id"])     # left out on purpose, not an unavailable image
                continue
        path = store.promote_asset(task_id, asset["id"])
        if path is not None:
            data = path.read_bytes()
            if len(data) > 30 * 1024 * 1024:
                raise ValueError("Retained report image exceeds file limit")
            name = hashlib.sha256(data).hexdigest() + path.suffix.lower()
            assets[name] = data
            images[asset["id"]] = "assets/" + name
            figures[asset["id"]] = dict(caption=asset["caption"], page=asset.get("page"), source_id=asset["source_id"])
    if wanted - images.keys():
        if result.status == "verified":
            result.status = "partial"
        reason = reason or "cited_image_unavailable"
        result.rejected.append(dict(id="report_images", reason="cited_image_unavailable",
                                    asset_ids=sorted(wanted - images.keys())))
    text, evidence, used = render(run=run, result=result, cards=cards, sources=sources,
                                 subquestions=subquestions, images=images, figures=figures)
    portrait = BRAND_PORTRAIT.read_bytes() if BRAND_PORTRAIT.is_file() else None
    brand = None
    if portrait:
        brand_name = hashlib.sha256(portrait).hexdigest() + ".png"
        assets[brand_name] = portrait
        brand = "assets/" + brand_name
    typst = render_typst(run=run, result=result, cards=cards, sources=sources,
                         subquestions=subquestions, images=images, figures=figures, brand=brand)
    check()
    provenance = dict(synthesis_version=VERSION,
        policy_sha256=fingerprint(model_policy), evidence_sha256=fingerprint(cards),
        model=model_policy.get("model") if isinstance(model_policy, dict) else None,
        used_card_ids=sorted(used), retained_asset_ids=sorted(images))
    revision = fingerprint(dict(report=text, evidence=evidence, typst=typst, renderer_policy=RENDER_POLICY, status=result.status,
                                provenance=provenance, assets=sorted(assets)))
    cancel = threading.Event()
    preparation = asyncio.create_task(asyncio.to_thread(prepare_report, workspace=workspace, task_id=task_id,
        report=text, evidence=evidence, typst=typst, typst_binary=typst_binary,
        pdf_timeout_seconds=pdf_timeout_seconds, deadline=deadline, cancel=cancel,
        status=result.status, assets=assets, provenance=provenance, revision=revision))
    try:
        prepared = await asyncio.shield(preparation)
    except asyncio.CancelledError:
        cancel.set()
        # The thread owns staging until it exits. Drain even repeated cancellation
        # before discarding files, so no compiler can outlive its preparation.
        while not preparation.done():
            try:
                await asyncio.shield(preparation)
            except asyncio.CancelledError:
                continue
            except BaseException:
                break
        if not preparation.cancelled() and preparation.exception() is None:
            preparation.result().discard()
        raise
    try:
        # The app view and the portable Markdown have different asset roots.
        for asset_id, relative in images.items():
            text = text.replace(f"]({relative})", f"](/research/{task_id}/assets/{asset_id})")
        cited = {c["source_id"] for c in cards if c["id"] in used}
        report = ResearchReport(text, evidence, result.status, prepared.files,
            [dict(id=s["label"], title=s["title"], url=safe_source_url(s["url"])) for s in sources if s["id"] in cited], used,
            result.rejected, set(images), reason, result.coverage)
        check()
        if publish is not None:
            publication = publish(prepared, report)
            if inspect.isawaitable(publication):
                await publication
        else:
            prepared.publish()
        return report
    finally:
        prepared.discard()
