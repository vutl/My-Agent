"""Render citations and evidence links from server-owned identities only."""
import hashlib
import json
import re
from urllib.parse import quote, urlsplit

from app.agents.research_synthesis import inventory, valid_extract


WORDS = {
    "en": dict(summary="Brief answer and conclusion", sources="Cited sources", evidence="Evidence appendix",
        limitations="Coverage and verification limits", status="Verification status", stop="Collection stopped because",
        partial="Some claims or sections could not be fully verified; this is not a complete answer.",
        no_answer="The retained evidence is insufficient for a verified synthesis.", inference="Interpretation",
        visual="Visual inference (model-generated description)", proposal="Proposal", quote="Retained quote", locator="Locator", origin="Provenance", used="Used by claims",
        accessed="accessed", rejected="Rejected draft items", missing="Unanswered research questions"),
    "vi": dict(summary="Trả lời ngắn và kết luận", sources="Nguồn được trích dẫn", evidence="Phụ lục bằng chứng",
        limitations="Giới hạn bằng chứng và kiểm chứng", status="Trạng thái kiểm chứng", stop="Dừng thu thập vì",
        partial="Một số nhận định hoặc mục chưa được kiểm chứng đầy đủ; đây chưa phải câu trả lời hoàn chỉnh.",
        no_answer="Bằng chứng đã giữ lại chưa đủ để tổng hợp câu trả lời được kiểm chứng.", inference="Diễn giải",
        visual="Suy luận từ hình ảnh (mô tả do mô hình tạo)", proposal="Đề xuất", quote="Trích dẫn được giữ lại", locator="Vị trí", origin="Nguồn gốc", used="Dùng cho nhận định",
        accessed="truy cập", rejected="Nhận định nháp bị loại", missing="Câu hỏi nghiên cứu còn thiếu"),
}


def escape(value):
    # Metadata and quotes are not instructions or Markdown authored by Aya.
    return re.sub(r"([\\`*_{}\[\]<>|#!])", r"\\\1", str(value or "")).replace("\r", " ")


def anchor(card_id):
    return "card-" + hashlib.sha256(card_id.encode()).hexdigest()[:16]


def _url(url):
    try:
        parsed = urlsplit(str(url))
        if parsed.username or parsed.password:
            return "URL omitted (embedded credentials)"
        if parsed.scheme == "library":
            identity = str(url).split(":", 1)[1]
            if not identity or "/" in identity or "\\" in identity or identity in {".", ".."}:
                return "URL unavailable"
            return "<" + quote(str(url), safe=":/?&=+#%@;,-._~") + ">"
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return "URL unavailable"
    except ValueError:
        return "URL unavailable"
    return "<" + quote(str(url), safe=":/?&=+#%@;,-._~") + ">"


def safe_source_url(value):
    """Metadata must follow the same credential/path rules as rendered links."""
    return str(value) if _url(value).startswith("<") else None


def render(*, run, result, cards, sources, subquestions=(), images=None):
    """images maps retained asset ids to safe report-relative paths.

    No source-provided filesystem paths reach Markdown. The caller must copy
    these images into the atomic export together with both Markdown files.
    """
    words = WORDS["vi" if str(run.get("language", "en")).startswith("vi") else "en"]
    cards = inventory(cards)
    sources = {s["id"]: s for s in sources}
    images = images or {}
    used, claim_map = set(), {}
    lines = ["# " + escape(run["question"]), "", f"{words['status']}: **{result.status}**."]
    if result.status == "interim":
        lines += ["", "**" + ("Báo cáo tạm thời — tổng hợp và kiểm chứng chưa hoàn tất."
                   if str(run.get("language", "en")).startswith("vi") else
                   "Interim report — synthesis and support review are incomplete.") + "**", "",
                  escape(result.coverage.get("reason", "synthesis_incomplete"))]
    claim_index = 0

    def citations(refs):
        labels = []
        for identity in refs:
            card = cards[identity]
            label = sources[card["source_id"]]["label"]
            if not re.fullmatch(r"[WS]\d+", label or ""):
                raise ValueError("Invalid retained source label")
            used.add(identity)
            claim_map.setdefault(identity, []).append(claim_index)
            if label not in labels:
                labels.append(label)
        return " ".join(f"[{label}]" for label in labels)

    def generated(refs):
        return any(cards[c].get("origin") == "vision" or any(p.get("origin") == "vision"
                   for p in cards[c].get("provenance", [])) for c in refs)

    def block(item):
        nonlocal claim_index
        claim_index += 1
        refs = citations(item["card_ids"])
        prefix = f"**{words[item['kind']]}:** " if item["kind"] != "finding" else ""
        if generated(item["card_ids"]):
            prefix = f"**{words['visual']}:** " + prefix
        return ["", f'<a id="claim-{claim_index}"></a>', prefix + escape(item["text"]) + " " + refs]

    if result.overview:
        lines += ["", "## " + words["summary"]]
        last_context = None
        for item in result.overview:
            if result.coverage.get("overview_mode") == "extract" or item.get("section_id") not in {None, "overview"}:
                if not valid_extract(item, result.sections):
                    continue
                context = (item["section_id"], item["section_title"])
                if context != last_context:
                    lines += ["", "### " + escape(item["section_title"])]
                last_context = context
            lines += block(item)
    if not any(s["blocks"] or s["tables"] for s in result.sections):
        lines += ["", words["no_answer"]]
    for section in result.sections:
        if not section["blocks"] and not section["tables"]:
            continue
        lines += ["", "## " + escape(section["title"])]
        section_used = set()
        for item in section["blocks"]:
            lines += block(item)
            section_used.update(item["card_ids"])
        for table in section["tables"]:
            lines += ["", "| " + " | ".join(escape(c).replace("\n", " ") for c in table["columns"]) + " | " + words["sources"] + " |",
                      "| " + " | ".join("---" for _ in range(len(table["columns"]) + 1)) + " |"]
            for row in table["rows"]:
                claim_index += 1
                refs = citations(row["card_ids"])
                if generated(row["card_ids"]):
                    refs += " — " + words["visual"]
                lines.append("| " + " | ".join(escape(c).replace("\n", " ") for c in row["cells"]) +
                             f' | <a id="claim-{claim_index}"></a>{refs} |')
                section_used.update(row["card_ids"])
        for asset_id in sorted({p.get("asset_id") for identity in section_used
                                for p in cards[identity].get("provenance", []) if p.get("asset_id")}):
            path = images.get(asset_id)
            if path:
                if not re.fullmatch(r"assets/[a-f0-9]+\.(png|jpg|jpeg|webp)", path):
                    raise ValueError("Unsafe report image link")
                lines += ["", f"![Retained cited figure]({path})"]
    lines += ["", "## " + words["limitations"], "", f"{words['stop']}: `{escape(run.get('stop_reason') or 'unknown')}`."]
    lines += ["", ("Kiểm tra hỗ trợ từ bằng chứng đã lưu; không phải bảo đảm đầy đủ hay điểm đánh giá chất lượng độc lập."
                   if str(run.get("language", "en")).startswith("vi") else
                   "Support review against retained evidence, not a completeness guarantee or an independent quality score.")] if result.status != "interim" else []
    if result.status != "verified":
        lines += ["", words["partial"]]
    missing = [s["text"] for s in subquestions if s.get("status") != "covered" or
               result.coverage.get("questions", {}).get(s["id"], "reviewed") != "reviewed"]
    if missing:
        lines += ["", words["missing"] + ":", *["- " + escape(q) for q in missing]]
    directions = run.get("brief", {}).get("further_directions", [])
    if directions:
        lines += ["", ("Hướng nghiên cứu chưa giải quyết" if str(run.get("language", "en")).startswith("vi")
                        else "Unresolved research directions") + ":", *["- " + escape(q) for q in directions]]
    cited_sources = {cards[identity]["source_id"] for identity in used}
    lines += ["", "## " + words["sources"]]
    for source in sorted((sources[x] for x in cited_sources), key=lambda s: s["label"]):
        lines += ["", f"- [{source['label']}] {escape(source['title'])} — {_url(source['url'])} "
                  f"({words['accessed']} {escape(source.get('fetched_at') or 'unknown')}). "
                  f"{escape(source.get('content_status') or 'coverage unknown')}; "
                  f"{escape(json.dumps(source.get('coverage') or {}, ensure_ascii=False))}"]
    lines += ["", f"[{words['evidence']}](evidence.md)"]
    for source_id in sorted(cited_sources):
        source = sources[source_id]
        target = _url(source["url"])
        if not target.startswith("<http"):
            identity = min(c for c in used if cards[c]["source_id"] == source_id)
            target = "evidence.md#" + anchor(identity)
        lines += [f"[{source['label']}]: {target}"]
    appendix = ["# " + words["evidence"], "", f"{words['status']}: {result.status}."]
    appendix += ["", "## " + ("Danh mục nguồn đã đọc và lần đọc thất bại" if str(run.get("language", "en")).startswith("vi")
                              else "Read sources and unreadable attempts")]
    for source in sources.values():
        if source.get("status") not in {"read", "unreadable"}:
            continue
        source_anchor = "source-" + hashlib.sha256(source["id"].encode()).hexdigest()[:16]
        coverage = source.get("coverage") or {}
        if source.get("status") == "unreadable":
            extent = "unreadable"
        elif source.get("content_status") == "abstract_only":
            extent = "abstract-only"
        elif coverage.get("complete") is True and source.get("content_status") in {"full_text", "fulltext"}:
            extent = "full-text"
        else:
            extent = "partial/unknown coverage"
        appendix += ["", f'<a id="{source_anchor}"></a>',
            "### " + escape(source.get("label") or source["id"]), "",
            f'{escape(source.get("title"))} — {_url(source.get("url"))}', "",
            f'{words["accessed"]}: {escape(source.get("fetched_at") or "unknown")}; {extent}; '
            + ("cited" if source["id"] in cited_sources else "uncited"), "",
            escape(json.dumps(coverage, ensure_ascii=False)), "",
            f'[Source register entry](#{source_anchor})']
    # Retain all quotes for audit, but distinguish unused evidence explicitly.
    for identity, card in cards.items():
        source = sources[card["source_id"]]
        appendix += ["", f'<a id="{anchor(identity)}"></a>', f"## {escape(identity)} — [{source['label']}]",
            "", escape(source["title"]), "", _url(source["url"]), "",
            f"{words['accessed']}: {escape(source.get('fetched_at') or 'unknown')}; "
            f"{escape(source.get('content_status') or 'coverage unknown')}; "
            f"{escape(json.dumps(source.get('coverage') or {}, ensure_ascii=False))}", "",
            f"{words['locator']}: {escape(card.get('locator'))}", "",
            f"{words['origin']}: {escape(json.dumps(card.get('provenance') or [], ensure_ascii=False))}", "",
            f"confidence: {escape(card.get('confidence', 'unknown'))}; stance: {escape(card.get('stance', 'unknown'))}", "",
            f"aliases: {escape(', '.join(card.get('duplicate_card_ids', [])))}", "",
            words["quote"] + ":", *["> " + escape(line) for line in card["quote"].splitlines()], "",
            words["used"] + ": " + (", ".join(f"[{n}](report.md#claim-{n})" for n in claim_map.get(identity, [])) or "—")]
    appendix += ["", "## Coverage / evidence selection", "", escape(json.dumps(result.coverage, ensure_ascii=False, indent=2))]
    appendix += ["", "## " + words["rejected"], "", escape(json.dumps(result.rejected, ensure_ascii=False, indent=2))]
    return "\n".join(lines) + "\n", "\n".join(appendix) + "\n", used
