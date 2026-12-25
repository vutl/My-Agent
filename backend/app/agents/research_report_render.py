"""Render citations and evidence links from server-owned identities only."""
import hashlib
import html
import json
import re
from urllib.parse import quote, urlsplit

from app.agents.research_report_math import POLICY, scan, typst_string
from app.services.research_quality import quality_label, quality_summary, source_quality
from app.agents.research_report_visuals import chart_spec, chart_svg, diagram_mermaid, diagram_svg, fenced
from app.agents.research_synthesis import inventory, valid_extract


WORDS = {
    "en": dict(summary="Key conclusions", sources="Cited sources", evidence="Evidence appendix",
        limitations="Coverage and verification limits", status="Verification status", stop="Collection stopped because",
        status_labels=dict(interim="interim", partial="partial", verified="verified"),
        partial="Some claims or sections could not be fully verified; this is not a complete answer.",
        finding="Finding", figure="Retained cited figure",
        no_answer="The retained evidence is insufficient for a verified synthesis.", inference="Interpretation",
        visual="based on a model-generated figure description", proposal="Proposal", quote="Retained quote", locator="Locator", origin="Provenance", used="Used by claims",
        accessed="accessed", rejected="Rejected draft items", missing="Research questions without reviewed evidence (not answered)",
        thin="Answered, but collection stopped before two independent sources answered these directly; treat as provisional",
        stop_reasons=dict(budget="the collection budget (model calls / pages for this depth) ran out",
                          user_finish="you asked to finish", covered="every question had enough evidence",
                          saturated="new searches stopped finding new evidence", max_rounds="all search rounds were used"),
        read_full="full text", read_abstract="abstract only", read_excerpt="excerpt", read_partial="partial text",
        read_unknown="coverage unknown", pages="pages", lang="en", quality="Cited sources", strength="Evidence",
        strong="strong", moderate="moderate", weak="weak", reviewed="peer-reviewed/official", full="full text",
        other="other", figure_n="Figure", figure_source="Source", page="p.",
        chart_note="drawn by Aya from the reviewed table above", diagram_note="diagram drawn by Aya from the cited sources"),
    "vi": dict(summary="Kết luận chính", sources="Nguồn được trích dẫn", evidence="Phụ lục bằng chứng",
        limitations="Giới hạn bằng chứng và kiểm chứng", status="Trạng thái kiểm chứng", stop="Dừng thu thập vì",
        status_labels=dict(interim="tạm thời", partial="kiểm chứng một phần", verified="đã kiểm chứng"),
        partial="Một số nhận định hoặc mục chưa được kiểm chứng đầy đủ; đây chưa phải câu trả lời hoàn chỉnh.",
        finding="Kết quả", figure="Hình được trích dẫn đã giữ lại",
        no_answer="Bằng chứng đã giữ lại chưa đủ để tổng hợp câu trả lời được kiểm chứng.", inference="Diễn giải",
        visual="dựa trên mô tả hình do mô hình tạo", proposal="Đề xuất", quote="Trích dẫn được giữ lại", locator="Vị trí", origin="Nguồn gốc", used="Dùng cho nhận định",
        accessed="truy cập", rejected="Nhận định nháp bị loại", missing="Câu hỏi chưa trả lời được (không có bằng chứng qua kiểm chứng)",
        thin="Đã trả lời nhưng bằng chứng còn mỏng: thu thập dừng trước khi có hai nguồn độc lập trả lời trực tiếp; nên xem là tạm thời",
        stop_reasons=dict(budget="hết ngân sách thu thập (số lời gọi model / số trang cho mức độ này)",
                          user_finish="cậu yêu cầu kết thúc", covered="mọi câu hỏi đã đủ bằng chứng",
                          saturated="tìm thêm không ra bằng chứng mới", max_rounds="đã chạy hết số vòng tìm kiếm"),
        read_full="toàn văn", read_abstract="chỉ tóm tắt", read_excerpt="trích đoạn", read_partial="một phần",
        read_unknown="chưa rõ phạm vi đọc", pages="trang", lang="vi", quality="Nguồn được trích", strength="Độ vững",
        strong="mạnh", moderate="vừa", weak="yếu", reviewed="bình duyệt/chính thức", full="toàn văn", other="khác", figure_n="Hình", figure_source="Nguồn", page="tr.",
        chart_note="Aya vẽ từ bảng đã kiểm chứng ở trên", diagram_note="sơ đồ Aya tổng hợp từ các nguồn được trích"),
}


def verification_status(words, status):
    label = words["status_labels"].get(status, status)
    return f"{words['status']}: {label}."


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



RENDER_POLICY = "research-render-v3-typst-" + POLICY


def source_anchor(identity):
    return "source-" + hashlib.sha256(identity.encode()).hexdigest()[:16]


# Emphasis Aya writes in her own prose: **key term** (bold) and *defined term* (italic). A span is one
# short phrase on one line, without math, asterisks or a citation inside; at most MAX_EMPHASIS of each
# kind per block (more would be noise), the rest shows as plain text. Unmatched markers stay literal.
EMPHASIS = re.compile(r"\*\*(?=\S)([^*$\n\[\]]{1,80}?)(?<=\S)\*\*|(?<![*\w])\*(?=\S)([^*$\n\[\]]{1,80}?)(?<=\S)\*(?![*\w])")
MAX_EMPHASIS = 3


def emphasis_spans(text):
    """[(kind, text)] with kind None, "strong" or "emph"; markers removed from emphasised spans."""
    parts, previous, counts = [], 0, {"strong": 0, "emph": 0}
    for match in EMPHASIS.finditer(text):
        kind = "strong" if match.group(1) is not None else "emph"
        inner = match.group(1) if kind == "strong" else match.group(2)
        parts.append((None, text[previous:match.start()]))
        counts[kind] += 1
        parts.append((kind if counts[kind] <= MAX_EMPHASIS else None, inner))
        previous = match.end()
    parts.append((None, text[previous:]))
    # A "**" left unmatched (a span cut by math or a citation) is dropped rather than shown.
    return [(kind, part if kind else part.replace("**", "")) for kind, part in parts if part]


def emphasis_markdown(value):
    marks = {"strong": "**", "emph": "*", None: ""}
    return "".join(marks[kind] + escape(part) + marks[kind] for kind, part in emphasis_spans(str(value)))


def emphasis_typst(value):
    return "".join(typst_text(part) if kind is None else f"#{kind}[" + typst_text(part) + "]"
                   for kind, part in emphasis_spans(str(value)))


def math_markdown(value, *, html_cell=False, emphasis=False):
    """Preserve admitted LaTeX byte-for-byte, escape all surrounding data."""
    encode = html.escape if html_cell else (emphasis_markdown if emphasis else escape)
    parts, previous = [], 0
    for span in scan(str(value)):
        parts.append(encode(value[previous:span.start]))
        parts.append(span.original if span.admitted else encode(span.original).replace("$", "&#36;"))
        previous = span.end
    parts.append(encode(value[previous:]))
    return "".join(parts)


def typst_text(value, *, math=False, emphasis=False):
    value = str(value or "")
    if not math:
        return emphasis_typst(value) if emphasis else "#text(" + typst_string(value) + ")"
    plain = emphasis_typst if emphasis else typst_text
    parts, previous = [], 0
    after_display = False
    for span in scan(value):
        prose = value[previous:span.start]
        parts.append(plain(prose.lstrip(" \t") if after_display else prose))
        parts.append(("#" + ("mitex" if span.kind == "display" else "mi") +
                      "(" + typst_string(span.body) + ")") if span.admitted else typst_text(span.original))
        previous = span.end
        after_display = span.admitted and span.kind == "display"
    tail = value[previous:]
    if after_display:
        tail = tail.lstrip(" \t")
    if tail or not after_display:
        parts.append(plain(tail))
    return "".join(parts)


CAPTION_ABBREVIATIONS = {"fig", "figs", "eq", "eqs", "e.g", "i.e", "al", "vs", "no", "approx", "resp", "cf", "sec"}


def clean_caption(text, limit=300):
    """The paper's caption sentence. Parsed captions often run on into the body text
    ("... in remote area. II. SYSTEM MODEL As shown in ..."); keep the first sentence after the
    "Fig. N:" label."""
    text = " ".join(str(text or "").split())
    if not text:
        return ""
    label = re.match(r"(?i)(fig(?:ure)?s?\.?|table|tab\.)\s*[\dIVX]+[a-z]?\s*[:.]?\s*", text)
    start = label.end() if label else 0
    # A caption without a final period runs straight into "Figure 3 shows ..." or "As shown in ...".
    runon = re.search(r"\s(?:(?:Fig(?:ure)?s?\.?|Table)\s*\d|As shown\b|As illustrated\b)", text[start:])
    if runon:
        text = text[:start + runon.start()].rstrip()
    for match in re.finditer(r"\.\s", text[start:]):
        end = start + match.start()
        word = re.search(r"([\w.]+)$", text[:end])
        if end - start >= 4 and not (word and word.group(1).lower().rstrip(".") in CAPTION_ABBREVIATIONS):
            text = text[:end + 1]
            break
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + " …"
    return text


def page_url(source, page):
    """A link that opens the paper at ``page``: the PDF URL with #page=N, else the source URL."""
    candidates = [source.get("pdf_url"), source.get("url")]
    pdf = next((url for url in candidates if url and (str(url).lower().endswith(".pdf") or "/pdf/" in str(url))), None)
    if pdf is None and "arxiv.org/abs/" in str(source.get("url") or ""):
        pdf = str(source["url"]).replace("/abs/", "/pdf/")
    url = pdf or source.get("url")
    if not url or not safe_source_url(url):
        return None
    return f"{str(url).split('#')[0]}#page={int(page)}" if pdf and isinstance(page, int) and page > 0 else str(url)


def card_pages(card):
    pages = []
    for provenance in card.get("provenance") or []:
        page = provenance.get("page")
        if isinstance(page, int) and page > 0 and page not in pages:
            pages.append(page)
    if not pages:
        match = re.fullmatch(r"(?i)page\s+(\d+)", str(card.get("locator") or "").strip())
        if match:
            pages.append(int(match[1]))
    return pages


def label_order(source):
    """W1, W2, ..., W10 (numeric), web before library (S#)."""
    match = re.fullmatch(r"([A-Z]+)(\d+)", str(source.get("label") or ""))
    return (match[1], int(match[2])) if match else (str(source.get("label")), 0)


def source_reading(source, words):
    """What was read and when, for readers: "(accessed 2026-12-01; full text, 6/6 pages)".
    The machine-readable coverage stays in the evidence appendix."""
    coverage = source.get("coverage") or {}
    status = source.get("content_status")
    kind = {"full_text": words["read_full"], "fulltext": words["read_full"], "abstract_only": words["read_abstract"],
            "excerpt": words["read_excerpt"], "partial": words["read_partial"]}.get(status, words["read_unknown"])
    total, parsed = coverage.get("pages_total"), coverage.get("pages_parsed")
    if isinstance(total, int) and isinstance(parsed, int) and total and status not in {"abstract_only", "excerpt"}:
        kind += f", {parsed}/{total} {words['pages']}"
    date = str(source.get("fetched_at") or "")[:10] or "?"
    quality = quality_label(source_quality(source), words["lang"])
    return f"({quality}; {words['accessed']} {date}; {kind})"


def report_content(*, run, result, cards, sources, subquestions=(), images=None, figures=None):
    """One accepted-content traversal for both portable formats.

    ``figures`` maps retained asset ids to the paper's caption and page. Citations carry page links:
    refs are (label, source anchor, [(page, url)])."""
    figures = figures or {}
    figure_number = 0
    words = WORDS["vi" if str(run.get("language", "en")).startswith("vi") else "en"]
    cards = inventory(cards)
    sources = {s["id"]: s for s in sources}
    images = images or {}
    used, claim_map, events = set(), {}, []
    shown_images = set()
    claim_index = 0

    def heading(level, text):
        events.append(dict(type="heading", level=level, text=text))

    def paragraph(text):
        events.append(dict(type="paragraph", text=text))

    def citations(refs):
        labels = []
        for identity in refs:
            source = sources[cards[identity]["source_id"]]
            label = source["label"]
            if not re.fullmatch(r"[WS]\d+", label or ""):
                raise ValueError("Invalid retained source label")
            used.add(identity)
            claim_map.setdefault(identity, []).append(claim_index)
            entry = next((item for item in labels if item[0] == label), None)
            if entry is None:
                entry = (label, source_anchor(source["id"]), [])
                labels.append(entry)
            for page in card_pages(cards[identity]):
                url = page_url(source, page)
                if url and page not in [p for p, _ in entry[2]] and len(entry[2]) < 3:
                    entry[2].append((page, url))
        for _label, _target, pages in labels:
            pages.sort()
        return labels

    def generated(refs):
        return any(cards[c].get("origin") == "vision" or any(p.get("origin") == "vision"
                   for p in cards[c].get("provenance", [])) for c in refs)

    def strength(refs):
        """How much the cited sources can carry: kinds and reading depth, no model involved."""
        cited = {cards[c]["source_id"]: sources[cards[c]["source_id"]] for c in refs}
        reviewed = [x for x in cited.values() if source_quality(x)["tier"] in ("peer_reviewed", "official")]
        full = [x for x in reviewed if x.get("content_status") in ("full_text", "fulltext", "partial")]
        others = len(cited) - len(reviewed)
        level = ("strong" if len(full) >= 2 or (full and len(reviewed) >= 3) else
                 "moderate" if reviewed and (full or len(reviewed) >= 2 or others) else "weak")
        detail = f"{len(reviewed)} {words['reviewed']}" + (f" ({len(full)} {words['full']})" if full else "")
        if others:
            detail += f", {others} {words['other']}"
        return f"{words['strength']}: {words[level]} — {detail}"

    def block(item, conclusion=False):
        nonlocal claim_index, figure_number
        claim_index += 1
        if item.get("diagram"):
            figure_number += 1
            diagram = item["diagram"]
            events.append(dict(type="diagram", diagram=diagram, claim=claim_index, refs=citations(item["card_ids"]),
                               title=f"{words['figure_n']} {figure_number}. {diagram['title']}", note=words["diagram_note"]))
            return
        if item.get("style") == "subheading":
            claim_index -= 1                 # a framing, not a claim
            heading(3, item["text"])
            return
        # The kind (finding / inference / proposal) is review metadata; the prose itself says whose judgement it is.
        notes = [words["visual"]] if generated(item["card_ids"]) else []
        if conclusion and item["card_ids"]:
            notes.append(strength(item["card_ids"]))
        events.append(dict(type="claim", text=item["text"], style=item.get("style") or "paragraph",
                           items=item.get("items") or [], note="; ".join(notes),
                           refs=citations(item["card_ids"]), claim=claim_index))

    placements = result.coverage.get("figure_sections") or {}

    def pending_figures(section_id):
        """Paper figures the visuals step placed in this section (by caption), not shown yet."""
        return [asset_id for asset_id, target in sorted(placements.items()) if target == section_id
                and images.get(asset_id) and images[asset_id] not in shown_images
                and (figures.get(asset_id) or {}).get("source_id") in sources]

    def show_figure(asset_id, identities):
        nonlocal figure_number
        path = images.get(asset_id)
        if not path or path in shown_images:
            return                          # two assets of one picture (caption aliases): shown once
        shown_images.add(path)
        if not re.fullmatch(r"assets/[a-f0-9]+\.(png|jpg|jpeg|webp)", path):
            raise ValueError("Unsafe report image link")
        figure_number += 1
        meta = figures.get(asset_id) or {}
        caption = clean_caption(meta.get("caption"))
        page = meta.get("page") if isinstance(meta.get("page"), int) else None
        refs = []
        for source in sorted((sources[identity] for identity in identities), key=label_order):
            url = page_url(source, page) if page else None
            refs.append((source["label"], source_anchor(source["id"]), [(page, url)] if url else []))
        title = f"{words['figure_n']} {figure_number}." + (f" {caption}" if caption else "")
        events.append(dict(type="figure", path=path, title=title, refs=refs,
            text=title + " — " + words["figure_source"] + ": " +
                 ", ".join(f"[{label}]" + (f" {words['page']} {pages[0][0]}" if pages else "")
                           for label, _target, pages in refs)))

    heading(1, run["question"])
    if result.status == "interim":
        paragraph("Báo cáo tạm thời — tổng hợp và kiểm chứng chưa hoàn tất." if words is WORDS["vi"] else
                  "Interim report — synthesis and support review are incomplete.")
        paragraph(result.coverage.get("reason", "synthesis_incomplete"))
    if result.overview:
        heading(2, words["summary"])
        last_context = None
        for item in result.overview:
            if result.coverage.get("overview_mode") == "extract" or item.get("section_id") not in {None, "overview"}:
                if not valid_extract(item, result.sections):
                    continue
                context = (item["section_id"], item["section_title"])
                if context != last_context:
                    heading(3, item["section_title"])
                last_context = context
            block(item, conclusion=True)
    if not any(s["blocks"] or s["tables"] for s in result.sections):
        paragraph(words["no_answer"])
    for section in result.sections:
        if not section["blocks"] and not section["tables"]:
            continue
        heading(2, section["title"])
        section_used = set()
        for item in section["blocks"]:
            block(item)
            section_used.update(item["card_ids"])
            cited_sources = {cards[c]["source_id"] for c in item["card_ids"] if c in cards}
            for asset_id in pending_figures(section.get("id")):
                if figures[asset_id]["source_id"] in cited_sources:
                    show_figure(asset_id, {figures[asset_id]["source_id"]})
        for table in section["tables"]:
            rows = []
            for row in table["rows"]:
                claim_index += 1
                rows.append(dict(cells=row["cells"], refs=citations(row["card_ids"]), claim=claim_index,
                                 warning=words["visual"] if generated(row["card_ids"]) else ""))
                section_used.update(row["card_ids"])
            events.append(dict(type="table", columns=table["columns"] + [words["sources"]], rows=rows))
            spec = chart_spec(table, table["chart"]) if table.get("chart") and table["rows"] else None
            if spec:
                figure_number += 1
                events.append(dict(type="chart", spec=spec, note=words["chart_note"],
                                   title=f"{words['figure_n']} {figure_number}. {spec['title']}"))
        asset_sources = {}
        for identity in sorted(section_used):
            for provenance in cards[identity].get("provenance", []):
                if provenance.get("asset_id"):
                    asset_sources.setdefault(provenance["asset_id"], set()).add(cards[identity]["source_id"])
        def figure_order(item):
            asset_id, identities = item
            first = min((sources[identity] for identity in identities), key=label_order)
            page = (figures.get(asset_id) or {}).get("page")
            return (label_order(first), page if isinstance(page, int) else 10**6, asset_id)
        for asset_id, identities in sorted(asset_sources.items(), key=figure_order):
            show_figure(asset_id, identities)
        for asset_id in pending_figures(section.get("id")):
            show_figure(asset_id, {figures[asset_id]["source_id"]})
    heading(2, words["limitations"])
    cited_now = [sources[cards[identity]["source_id"]] for identity in used]
    if cited_now:
        unique = list({source["id"]: source for source in cited_now}.values())
        paragraph(f"{words['quality']}: {len(unique)} — {quality_summary(unique, words['lang'])}.")
    paragraph(verification_status(words, result.status))
    stop = run.get("stop_reason") or "unknown"
    paragraph(f"{words['stop']}: {words['stop_reasons'].get(stop, stop)}.")
    if result.status != "interim":
        paragraph("Kiểm tra hỗ trợ từ bằng chứng đã lưu; không phải bảo đảm đầy đủ hay điểm đánh giá chất lượng độc lập."
                  if words is WORDS["vi"] else
                  "Support review against retained evidence, not a completeness guarantee or an independent quality score.")
    if result.status != "verified":
        paragraph(words["partial"])
    # Two different gaps: a question the report could not answer, and one it answered on thin collection.
    answered = {identity for identity, state in result.coverage.get("questions", {}).items() if state == "reviewed"}
    missing = [s["text"] for s in subquestions if s["id"] not in answered and result.coverage.get("questions")
               or not result.coverage.get("questions") and s.get("status") != "covered"]
    thin = [s["text"] for s in subquestions if s["id"] in answered and s.get("status") != "covered"]
    for label, questions in ((words["missing"], missing), (words["thin"], thin)):
        if questions:
            paragraph(label + ":")
            for question in questions:
                paragraph(question)
    directions = run.get("brief", {}).get("further_directions", [])
    if directions:
        paragraph("Hướng nghiên cứu chưa giải quyết" if words is WORDS["vi"] else "Unresolved research directions")
        for direction in directions:
            paragraph(direction)
    cited_sources = {cards[identity]["source_id"] for identity in used}
    heading(2, words["sources"])
    for source in sorted((sources[x] for x in cited_sources), key=label_order):
        events.append(dict(type="source", source=source, destination=source_anchor(source["id"]),
            text=f"[{source['label']}] {source['title']}", coverage=source_reading(source, words)))
    return events, words, cards, sources, used, claim_map, cited_sources


def render(*, run, result, cards, sources, subquestions=(), images=None, figures=None):
    events, words, cards, sources, used, claim_map, cited_sources = report_content(
        run=run, result=result, cards=cards, sources=sources, subquestions=subquestions, images=images,
        figures=figures)
    lines = []

    def refs(item):
        # "[W4 tr. 3](<…pdf#page=3>)" opens the paper at the cited page; "[W4](#source-…)" (no page)
        # opens the reference entry. Other pages stay in the evidence appendix.
        return " ".join(f"[{label} {words['page']} {entries[0][0]}](<{entries[0][1]}>)" if entries
                        else f"[{label}](#{target})" for label, target, entries in item["refs"])
    for event in events:
        kind = event["type"]
        lines.append("")
        if kind == "heading":
            lines.append("#" * event["level"] + " " + escape(event["text"]))
        elif kind == "paragraph":
            lines.append(escape(event["text"]))
        elif kind == "claim":
            note = f" *({escape(event['note'])})*" if event["note"] else ""
            lines.append(f'<a id="claim-{event["claim"]}"></a>')
            if event["style"] == "bullets":
                lines += ["- " + math_markdown(entry, emphasis=True).replace("\n", " ") for entry in event["items"]]
                lines[-1] += " " + refs(event) + note
            elif event["style"] == "quote":
                lines.append("> " + math_markdown(event["text"], emphasis=True).replace("\n", " ") + " " + refs(event) + note)
            else:
                lines.append(math_markdown(event["text"], emphasis=True) + " " + refs(event) + note)
        elif kind == "figure":
            lines += [f'![{escape(event["title"])}]({event["path"]})', "",
                      "*" + escape(event["title"]) + "* — " + words["figure_source"] + ": " + refs(event)]
        elif kind == "chart":
            lines += [fenced("chart", event["spec"]), "", "*" + escape(event["title"]) + "* — " + escape(event["note"])]
        elif kind == "diagram":
            # With pictograms the app draws Aya's SVG; plain box charts stay portable Mermaid.
            drawing = (fenced("svg", diagram_svg(event["diagram"], font="Inter, system-ui, sans-serif"))
                       if event["diagram"].get("icons") else fenced("mermaid", diagram_mermaid(event["diagram"])))
            lines += [f'<a id="claim-{event["claim"]}"></a>', drawing, "",
                      "*" + escape(event["title"]) + "* — " + escape(event["note"]) + ": " + refs(event)]
        elif kind == "table":
            # CommonMark pipe tables cannot contain raw pipes/newlines in math.
            # Use an HTML table for those cells, preserving formula bodies exactly.
            html_table = any(span.admitted and ("|" in span.original or "\n" in span.original)
                             for row in event["rows"] for cell in row["cells"] for span in scan(cell))
            if html_table:
                lines += ["<table>", "<tr>" + "".join("<th>" + html.escape(c) + "</th>" for c in event["columns"]) + "</tr>"]
                for row in event["rows"]:
                    links = " ".join(f'<a href="#{target}">[{label}]</a>' + "".join(
                        f' <a href="{html.escape(url)}">{words["page"]} {page}</a>' for page, url in entries)
                        for label, target, entries in row["refs"])
                    lines.append("<tr>" + "".join("<td>" + math_markdown(c, html_cell=True) + "</td>" for c in row["cells"]) +
                                 f'<td id="claim-{row["claim"]}">' + links + html.escape(row["warning"]) + "</td></tr>")
                lines.append("</table>")
            else:
                lines += ["| " + " | ".join(escape(c).replace("\n", " ") for c in event["columns"]) + " |",
                          "| " + " | ".join("---" for _ in event["columns"]) + " |"]
                for row in event["rows"]:
                    lines.append("| " + " | ".join(math_markdown(c).replace("\n", " ") for c in row["cells"]) +
                                 f' | <a id="claim-{row["claim"]}"></a>' + refs(row) + " " + escape(row["warning"]) + " |")
        elif kind == "source":
            source = event["source"]
            lines += [f'<a id="{event["destination"]}"></a>', "- " + escape(event["text"]) + " — " + _url(source["url"]) + " " + escape(event["coverage"])]
    lines += ["", f"[{words['evidence']}](evidence.md)"]
    for source_id in sorted(cited_sources):
        source = sources[source_id]
        lines.append(f"[{source['label']}]: #{source_anchor(source_id)}")
    appendix = ["# " + words["evidence"], "", verification_status(words, result.status)]
    appendix += ["", "## " + ("Danh mục nguồn đã đọc và lần đọc thất bại" if str(run.get("language", "en")).startswith("vi")
                              else "Read sources and unreadable attempts")]
    for source in sources.values():
        if source.get("status") not in {"read", "unreadable"}:
            continue
        register_anchor = "source-" + hashlib.sha256(source["id"].encode()).hexdigest()[:16]
        coverage = source.get("coverage") or {}
        if source.get("status") == "unreadable":
            extent = "unreadable"
        elif source.get("content_status") == "abstract_only":
            extent = "abstract-only"
        elif coverage.get("complete") is True and source.get("content_status") in {"full_text", "fulltext"}:
            extent = "full-text"
        else:
            extent = "partial/unknown coverage"
        appendix += ["", f'<a id="{register_anchor}"></a>',
            "### " + escape(source.get("label") or source["id"]), "",
            f'{escape(source.get("title"))} — {_url(source.get("url"))}', "",
            f'{words["accessed"]}: {escape(source.get("fetched_at") or "unknown")}; {extent}; '
            + ("cited" if source["id"] in cited_sources else "uncited"), "",
            escape(json.dumps(coverage, ensure_ascii=False)), "",
            f'[Source register entry](#{register_anchor})']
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
    return "\n".join(lines).lstrip("\n") + "\n", "\n".join(appendix) + "\n", used



def render_typst(*, run, result, cards, sources, subquestions=(), images=None, figures=None, brand=None):
    events, words, _, _, _, _, _ = report_content(run=run, result=result, cards=cards,
        sources=sources, subquestions=subquestions, images=images, figures=figures)
    language = "vi" if str(run.get("language", "en")).startswith("vi") else "en"
    lines = ['#import "@preview/mitex:0.2.6": mi, mitex',
             '#set text(font: "Libertinus Serif", lang: "' + language + '")',
             '#show math.equation: set text(font: "New Computer Modern Math")',
             '#set page(margin: 22mm)', '#set par(justify: true)',
             # Tables: ragged cells, smaller text, English words may hyphenate instead of overflowing.
             '#show table: set par(justify: false)',
             '#show table: set text(size: 8.5pt, hyphenate: true)',
             '#show table.cell: set text(lang: "en")',
             '#set table(stroke: 0.4pt + luma(205), inset: 5pt, fill: (x, y) => if y == 0 { luma(236) })',
             '#show table.cell.where(y: 0): strong']
    if brand:
        # Aya's mark above the title, as assistants sign their exports: her portrait in a circle and her name.
        lines += ['#grid(columns: (auto, auto), column-gutter: 9pt, align: horizon,',
                  '  box(width: 30pt, height: 30pt, radius: 50%, clip: true, fill: rgb("#e8eefc"), '
                  'stroke: 0.6pt + rgb("#c9d3e6"), image(' + typst_string(brand) + ', width: 100%)),',
                  '  text(size: 17pt, weight: "bold", fill: rgb("#1b2330"))[Aya])',
                  '#v(10pt)']
    def refs(item):
        parts = []
        for label, target, entries in item["refs"]:
            page = next(((n, url) for n, url in entries if safe_source_url(url.split("#")[0])), None)
            if page:
                parts.append('#link(' + typst_string(page[1]) + ')[' + typst_text(f"[{label} {words['page']} {page[0]}]") + ']')
            else:
                parts.append('#link(label(' + typst_string(target) + '))[' + typst_text("[" + label + "]") + ']')
        return '#text(size: 0.85em, fill: rgb("#2f5d9a"))[' + " ".join(parts) + ']' if parts else ""
    for event in events:
        kind = event["type"]
        lines.append("")
        if kind == "heading":
            lines.append(f'#heading(level: {event["level"]})[' + typst_text(event["text"]) + ']')
        elif kind == "paragraph":
            lines.append(typst_text(event["text"]))
        elif kind == "claim":
            note = (' #emph[' + typst_text("(" + event["note"] + ")") + ']') if event["note"] else ""
            if event["style"] == "bullets":
                items = ['[' + typst_text(entry, math=True, emphasis=True) + ']' for entry in event["items"]]
                items[-1] = items[-1][:-1] + ' ' + refs(event) + note + ']'
                lines.append('#list(' + ", ".join(items) + ')')
            elif event["style"] == "quote":
                lines.append('#block(inset: (left: 10pt, y: 3pt), stroke: (left: 2pt + rgb("#7d9cc7")))[#emph['
                             + typst_text(event["text"], math=True, emphasis=True) + '] ' + refs(event) + note + ']')
            else:
                lines.append(typst_text(event["text"], math=True, emphasis=True) + ' ' + refs(event) + note)
        elif kind == "figure":
            # Measure the caption at the figure width and reserve its gap plus
            # flow spacing. Contain fits the entire image in both dimensions.
            lines.append('#layout(size => {\n'
                         '  let caption = [' + typst_text(event["title"] + " — " + words["figure_source"] + ": ")
                         + refs(event) + ']\n'
                         '  let width = size.width * 0.9\n'
                         '  let natural = measure(image(' + typst_string(event["path"]) + ', width: width))\n'
                         '  let height = calc.min(natural.height, size.height - measure(caption, width: width).height - (2em).to-absolute())\n'
                         '  [#figure(image(' + typst_string(event["path"]) + ', width: width, height: height, fit: "contain"), '
                         'caption: caption, gap: 0.65em, numbering: none, placement: none)]\n'
                         '})')
        elif kind == "chart":
            lines.append('#figure(image(bytes(' + typst_string(chart_svg(event["spec"])) + '), format: "svg", width: 92%), '
                         'caption: [' + typst_text(event["title"] + " — " + event["note"]) + '], numbering: none)')
        elif kind == "diagram":
            svg = diagram_svg(event["diagram"])
            natural = float(re.search(r'width="([\d.]+)"', svg).group(1))
            lines.append('#figure(image(bytes(' + typst_string(svg) + '), format: "svg", width: '
                         + f"{min(100, natural / 6.6):.0f}%" + '), caption: [' + typst_text(event["title"] + " — "
                         + event["note"] + ": ") + refs(event) + '], numbering: none) <claim-' + str(event["claim"]) + '>')
        elif kind == "table":
            cells = ['[' + typst_text(c) + ']' for c in event["columns"]]
            for row in event["rows"]:
                cells.extend('[' + typst_text(c, math=True) + ']' for c in row["cells"])
                cells.append('[' + refs(row) + ' ' + typst_text(row["warning"]) + ']')
            count = len(event["columns"])
            widths = "(" + ", ".join(["1.3fr"] + ["1fr"] * (count - 2) + ["0.7fr"]) + ")"
            lines.append('#table(columns: ' + widths + ', ' + ',\n'.join(cells) + ')')
        elif kind == "source":
            source = event["source"]
            url = safe_source_url(source["url"])
            link = '#link(' + typst_string(url) + ')[' + typst_text(url) + ']' if url else typst_text(_url(source["url"]))
            lines.append('#block[' + typst_text(event["text"]) + ' — ' + link + ' ' + typst_text(event["coverage"]) +
                         '] <' + event["destination"] + '>')
    return "\n".join(lines) + "\n"
