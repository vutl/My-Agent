"""R2's deterministic interim report; the entry point is the R3 contract."""
from collections import defaultdict
import re

from app.agents.research_report_render import escape, _url
from app.agents.research_synthesis import Synthesis, inventory


LABELS = {
    "vi": {"assumptions": "Giả định", "none": "Chưa có bằng chứng phù hợp được giữ lại.",
           "further": "Hướng tìm hiểu tiếp", "sources": "Nguồn", "accessed": "truy cập",
           "web": "Trang web", "pdf": "PDF", "paper": "Bài báo khoa học", "wiki": "Wikipedia",
           "library": "Thư viện của cậu", "abstract_only": "Chỉ truy cập được trang giới thiệu/tóm tắt",
           "partial": "Phạm vi đọc chưa đầy đủ", "coverage": "Phạm vi đọc", "interim": "Báo cáo tạm thời",
           "visual_inference": "Suy luận từ hình ảnh (mô tả do mô hình tạo)"},
    "en": {"assumptions": "Assumptions", "none": "No usable retained evidence found.",
           "further": "Further directions", "sources": "Sources", "accessed": "accessed",
           "web": "Web pages", "pdf": "PDFs", "paper": "Papers", "wiki": "Wikipedia", "library": "Your library", "abstract_only": "Abstract/landing page only",
           "partial": "Partial coverage", "coverage": "Coverage", "interim": "Interim report",
           "visual_inference": "Visual inference (model-generated description)"},
}


def _plain(value):
    return escape(re.sub(r"\[([WS]\d+)\]", "", str(value)))


def _claim(card, labels):
    """A claim that fell back to its quote is shown as the source's own words."""
    if any(p.get("origin") == "vision" for p in card.get("provenance", [])):
        return labels["visual_inference"] + ": " + _plain(card["claim"]).strip()
    if card["claim"].strip() == card["quote"].strip():
        return "“" + _plain(card["quote"]).strip() + "”"
    return _plain(card["claim"])


async def write_report(run_id, store, deps=None, *, structured=False, reason="synthesis_incomplete"):
    if structured:
        sources = {s["id"] for s in store.sources(run_id) if s["status"] == "read" and s["label"]}
        cards = inventory([c for c in store.cards(run_id) if c["source_id"] in sources])
        sections = []
        for q in store.subquestions(run_id):
            blocks = [dict(text=c["quote"], kind="inference" if any(p.get("origin") == "vision"
                for p in c.get("provenance", [])) else "finding", card_ids=[c["id"]])
                for c in cards.values() if q["id"] in c.get("subq_ids", [c.get("subq_id")])]
            sections.append(dict(id=q["id"], title=q["text"], blocks=blocks, tables=[]))
        return Synthesis(sections, [], [dict(id="report", reason=reason)], "interim", dict(reason=reason))
    run = store.get(run_id)
    brief = run["brief"]
    text = LABELS["vi" if str(run.get("language") or "vi").casefold().startswith("vi") else "en"]
    # The user's question is the title; the objective is its restatement.
    lines = ["# " + _plain(run["question"]), "", "**" + text["interim"] + " — " + ("tổng hợp và kiểm chứng chưa hoàn tất." if run["language"].startswith("vi") else "synthesis and support review are incomplete.") + "**", "", "Stop: " + escape(run.get("stop_reason") or "unknown") + "; synthesis: " + escape(reason)]
    assets = {a["id"]: a for a in store.assets(run_id)}
    if brief.get("objective") and _plain(brief["objective"]).strip() != _plain(run["question"]).strip():
        lines += ["", _plain(brief["objective"])]
    if brief.get("assumptions"):
        lines += ["", "## " + text["assumptions"], *[f"- {_plain(x)}" for x in brief["assumptions"]]]
    sources = {s["id"]: s for s in store.sources(run_id) if s["status"] == "read" and s["label"]}
    cited = set()
    for subq in store.subquestions(run_id):
        lines += ["", "## " + _plain(subq["text"])]
        cards = [c for c in store.cards(run_id, subq["id"]) if c["source_id"] in sources]
        cited.update(c["source_id"] for c in cards)
        if not cards:
            lines.append(text["none"])
        for card in cards:
            lines.append(f"- {_claim(card, text)} [{sources[card['source_id']]['label']}]")
            asset_ids = {p.get("asset_id") for p in card.get("provenance", []) if p.get("asset_id")}
            for asset_id in sorted(asset_ids):
                asset = assets.get(asset_id)
                if not asset or asset["metadata"].get("quality_status") != "accepted":
                    continue
                path = store.promote_asset(run_id, asset_id)
                if path:
                    lines += ["", f"![Cited figure](/research/{run_id}/assets/{asset_id})", ""]
    if brief.get("further_directions"):
        lines += ["", "## " + text["further"], *[f"- {_plain(x)}" for x in brief["further_directions"]]]
    # Only sources the report cites; pages read without usable evidence are not sources.
    grouped = defaultdict(list)
    for source_id in cited:
        grouped[sources[source_id]["kind"]].append(sources[source_id])
    if grouped:
        lines += ["", "## " + text["sources"]]
    for kind, items in sorted(grouped.items()):
        lines += ["", "### " + text.get(kind, kind)]
        for source in sorted(items, key=lambda s: (s["label"][:1], int(s["label"][1:] or 0))):
            warnings = []
            if source.get("content_status") in {"abstract_only", "partial"}:
                warnings.append(text[source["content_status"]])
            coverage = source.get("coverage") or {}
            if coverage.get("tables") == "native_caption_fallback" and text["partial"] not in warnings:
                warnings.append(text["partial"] + " (tables)")
            if coverage.get("pages_total") is not None:
                warnings.append(f"{text['coverage']}: {coverage.get('pages_parsed', 0)}/{coverage['pages_total']}")
            suffix = " — " + "; ".join(warnings) if warnings else ""
            lines.append(f"- [{source['label']}] {_plain(source['title'])} — {_url(source['url'])} ({text['accessed']} {source['fetched_at'][:10]}){suffix}")
    return "\n".join(lines)
