"""make_document: turn Markdown into finished files in the workspace.

Formats: PDF (pandoc -> Typst -> PDF, styled), Word (.docx), LaTeX source
(.tex), LaTeX compiled to PDF (tectonic), Typst source (.typ) and the Markdown
itself. Figures are images the model made first (run_python + matplotlib) and
referenced with ``![caption](path)`` (relative paths are in the workspace;
secret folders are refused); they are copied next to the document. ```chart blocks become tables, so their data
is kept in every format.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any
import unicodedata

from app.tools import policy
from app.tools.registry import Tool, ToolContext, ToolResult, ToolSource

FORMATS = ("pdf", "md", "docx", "tex", "latex_pdf", "typ")
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".pdf"}
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\((<[^>]+>|[^)\s]+)((?:\s+\"[^\"]*\")?)\)")
_CHART_RE = re.compile(r"^```chart[^\n]*\n(.*?)^```[ \t]*$", re.DOTALL | re.MULTILINE)
_MAX_MARKDOWN = 400_000
_TIMEOUT = {"pandoc": 60, "typst": 90, "tectonic": 240}

# Typst rules added after pandoc's template: a clean report look (sans text,
# coloured headings, banded tables with a dark header row, page footer).
TYPST_STYLE = r"""
#let accent = rgb("#1f5f7a")
#let ink = rgb("#1c1c1a")
#set text(font: ("Helvetica Neue", "Arial", "Libertinus Serif"), size: 10.5pt, fill: ink)
#set par(justify: true, leading: 0.68em, spacing: 1.05em)
#show heading: set text(fill: accent, weight: "bold")
#show heading.where(level: 1): set text(size: 16pt)
#show heading.where(level: 2): set text(size: 13pt)
#show heading.where(level: 3): set text(size: 11.5pt)
#show heading: set block(above: 1.4em, below: 0.7em)
#show link: set text(fill: accent)
#set table(
  stroke: (x, y) => if y == 0 { none } else { (bottom: 0.4pt + luma(225)) },
  fill: (x, y) => if y == 0 { rgb("#1b2a41") } else if calc.even(y) { luma(246) } else { white },
  inset: (x: 8pt, y: 6pt),
)
#show table.cell.where(y: 0): set text(fill: white, weight: "bold")
#show table: set text(size: 9.5pt)
#show table: set par(justify: false)
#set table(align: left + top)
#show figure.caption: set text(size: 9pt, fill: luma(90))
#show raw.where(block: true): block.with(fill: luma(246), inset: 9pt, radius: 4pt, width: 100%)
#show quote: block.with(stroke: (left: 2pt + accent), inset: (left: 10pt, y: 4pt))
"""


def _fail(message: str) -> ToolResult:
    return ToolResult(content=message, summary=message[:120], ok=False)


def _slug(title: str) -> str:
    ascii_title = unicodedata.normalize("NFKD", title.replace("đ", "d").replace("Đ", "D"))
    ascii_title = ascii_title.encode("ascii", "ignore").decode()
    slug = re.sub(r"[^A-Za-z0-9]+", "-", ascii_title).strip("-").lower()
    return slug[:60].strip("-") or "document"


def _binary(name: str) -> str | None:
    # Homebrew's pandoc first: an older pandoc on PATH (e.g. Anaconda's) has no Typst writer.
    for candidate in (f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}"):
        if Path(candidate).is_file():
            return candidate
    return shutil.which(name)


def chart_to_table(spec_text: str) -> str:
    """A ```chart block as a Markdown table (its data, in every format)."""
    try:
        spec = json.loads(spec_text)
        series = spec.get("series") or []
        categories = (spec.get("x") or {}).get("categories")
        unit = (spec.get("y") or {}).get("unit")
        suffix = f" ({unit})" if unit else ""
        title = f"**{spec['title']}**\n\n" if spec.get("title") else ""
        if categories:
            head = "| " + " | ".join([str((spec.get("x") or {}).get("label") or "")] + [f"{s.get('name', '')}{suffix}" for s in series]) + " |"
            rows = [
                "| " + " | ".join([str(category)] + [
                    str(s["data"][i]) if i < len(s.get("data") or []) and s["data"][i] is not None else "—" for s in series]) + " |"
                for i, category in enumerate(categories)
            ]
        else:
            head = f"| Chuỗi | Nhãn | {(spec.get('x') or {}).get('label') or 'x'} | {(spec.get('y') or {}).get('label') or 'y'}{suffix} |"
            rows = [f"| {s.get('name', '')} | {p.get('label', '')} | {p.get('x', '')} | {p.get('y', '')} |"
                    for s in series for p in s.get("data") or [] if isinstance(p, dict)]
        separator = "|" + "---|" * (head.count("|") - 1)
        note = f"\n\n*{spec['note']}*" if spec.get("note") else ""
        return f"{title}{head}\n{separator}\n" + "\n".join(rows) + note
    except (ValueError, TypeError, KeyError, AttributeError):
        return "```\n" + spec_text + "```"


def _prepare_markdown(markdown: str, folder: Path, workspace: Path) -> tuple[str, list[str]]:
    """Copy referenced workspace images into the document folder; return text and problems."""
    problems: list[str] = []
    assets = folder / "assets"

    def image(match: re.Match) -> str:
        alt, raw, title = match.group(1), match.group(2).strip("<>"), match.group(3)
        if re.match(r"^[a-z]+://", raw):
            problems.append(f"remote image not embedded: {raw}")
            return f"*{alt}*"
        try:
            path = policy.resolve(raw, workspace)
            policy.check_readable(path)
        except policy.PathPolicyError as exc:
            problems.append(f"{raw}: {exc}")
            return f"*{alt}*"
        if path.suffix.lower() not in _IMAGE_SUFFIXES or not path.is_file():
            problems.append(f"not an image file: {raw}")
            return f"*{alt}*"
        assets.mkdir(exist_ok=True)
        target = assets / path.name
        if not target.exists():
            shutil.copy2(path, target)
        return f"![{alt}](assets/{path.name}{title})"

    text = _IMAGE_RE.sub(image, markdown)
    text = _CHART_RE.sub(lambda match: chart_to_table(match.group(1)), text)
    return text, problems


def _run(argv: list[str], cwd: Path, timeout: int) -> str | None:
    """None on success, else a short error."""
    try:
        completed = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return f"{Path(argv[0]).name} timed out after {timeout}s"
    except OSError as exc:
        return f"{Path(argv[0]).name}: {exc}"
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout).strip().splitlines()
        return f"{Path(argv[0]).name} failed: " + " | ".join(message[-6:])[:600]
    return None


def build_document(*, title: str, markdown: str, formats: list[str], folder: Path, workspace: Path,
                   author: str = "Aya") -> tuple[dict[str, Path], list[str]]:
    """Write the requested formats into ``folder``; returns created files and problems."""
    folder.mkdir(parents=True, exist_ok=True)
    body, problems = _prepare_markdown(markdown, folder, workspace)
    stem = _slug(title)
    front = {"title": title, "author": author, "date": datetime.now().strftime("%Y-%m-%d"),
             "lang": "vi" if re.search(r"[à-ỹđ]", markdown.casefold()) else "en"}
    source = folder / f"{stem}.md"
    header = ("---\n" + "".join(f"{key}: {json.dumps(value, ensure_ascii=False)}\n" for key, value in front.items())
              + "papersize: a4\nmargin:\n  x: 2.2cm\n  y: 2.4cm\nsection-numbering: \"1.1\"\n---\n\n")
    source.write_text(header + body.strip() + "\n", encoding="utf-8")
    created: dict[str, Path] = {}
    if "md" in formats:
        created["md"] = source
    pandoc = _binary("pandoc")
    needs_pandoc = {"pdf", "typ", "docx", "tex", "latex_pdf"} & set(formats)
    if needs_pandoc and not pandoc:
        return created, problems + ["pandoc is not installed: only Markdown was written"]
    reader = "markdown+tex_math_dollars+pipe_tables+grid_tables+raw_tex"
    # The title is the only level-1 heading: a body written from "##" starts its numbering at 1.
    shift = ["--shift-heading-level-by=-1"] if not re.search(r"^#\s", body, re.MULTILINE) else []
    if {"pdf", "typ"} & set(formats):
        style = folder / ".style.typ"
        style.write_text(TYPST_STYLE, encoding="utf-8")
        typ = folder / f"{stem}.typ"
        error = _run([pandoc, source.name, "-f", reader, *shift, "-t", "typst", "-s", "--include-in-header", style.name,
                      "-o", typ.name], folder, _TIMEOUT["pandoc"])
        style.unlink(missing_ok=True)
        if error:
            problems.append(error)
        else:
            if "typ" in formats:
                created["typ"] = typ
            if "pdf" in formats:
                typst = _binary("typst")
                pdf = folder / f"{stem}.pdf"
                error = _run([typst, "compile", "--root", str(folder), typ.name, pdf.name], folder, _TIMEOUT["typst"]) \
                    if typst else "typst is not installed"
                if error:
                    problems.append(error)
                else:
                    created["pdf"] = pdf
            if "typ" not in formats:
                typ.unlink(missing_ok=True)
    if "docx" in formats:
        docx = folder / f"{stem}.docx"
        error = _run([pandoc, source.name, "-f", reader, *shift, "-o", docx.name], folder, _TIMEOUT["pandoc"])
        problems.append(error) if error else created.__setitem__("docx", docx)
    if {"tex", "latex_pdf"} & set(formats):
        tex = folder / f"{stem}.tex"
        error = _run([pandoc, source.name, "-f", reader, *shift, "-t", "latex", "-s", "-V", "geometry:margin=2.2cm",
                      "-V", "mainfont=Arial", "-V", "colorlinks=true", "-V", "linkcolor=teal",
                      "-V", "urlcolor=teal", "-o", tex.name], folder, _TIMEOUT["pandoc"])
        if error:
            problems.append(error)
        else:
            created["tex"] = tex
            if "latex_pdf" in formats:
                tectonic = _binary("tectonic")
                if not tectonic:
                    problems.append("tectonic is not installed: the LaTeX source was written but not compiled")
                else:
                    # Same name as the Typst PDF would clash: the LaTeX build gets its own suffix.
                    build = folder / ".latex"
                    build.mkdir(exist_ok=True)
                    error = _run([tectonic, "--outdir", str(build), "--keep-logs", tex.name], folder, _TIMEOUT["tectonic"])
                    built = build / f"{stem}.pdf"
                    if error or not built.is_file():
                        problems.append(error or "tectonic produced no PDF")
                    else:
                        target = folder / f"{stem}-latex.pdf"
                        shutil.move(built, target)
                        created["latex_pdf"] = target
                    shutil.rmtree(build, ignore_errors=True)
    return created, problems


def _pages(path: Path) -> str:
    if path.suffix.lower() != ".pdf":
        return ""
    try:
        import pymupdf

        with pymupdf.open(path) as document:
            return f" ({document.page_count} page{'s' if document.page_count != 1 else ''})"
    except Exception:  # noqa: BLE001 (a page count is a courtesy)
        return ""


async def make_document(arguments: dict[str, Any], context: ToolContext) -> ToolResult:
    title = " ".join(str(arguments.get("title") or "").split())[:160]
    markdown = str(arguments.get("markdown") or "")
    if not title or not markdown.strip():
        return _fail("make_document needs a title and Markdown content")
    if len(markdown) > _MAX_MARKDOWN:
        return _fail(f"Markdown too long ({len(markdown):,} characters; limit {_MAX_MARKDOWN:,})")
    formats = arguments.get("formats") or ["pdf", "md"]
    if isinstance(formats, str):
        formats = [formats]
    unknown = sorted({str(f) for f in formats} - set(FORMATS))
    if unknown:
        return _fail(f"Unknown format(s): {', '.join(unknown)}; use {', '.join(FORMATS)}")
    workspace = context.workspace.expanduser()
    workspace.mkdir(parents=True, exist_ok=True)
    workspace = workspace.resolve()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = workspace / "documents" / f"{stamp}-{_slug(title)}"
    created, problems = await asyncio.to_thread(build_document, title=title, markdown=markdown,
                                                formats=[str(f) for f in formats], folder=folder, workspace=workspace)
    if not created:
        return _fail("Could not create the document: " + "; ".join(problems))
    lines = [f"Created in {folder}:"] + [f"- {kind}: {path}{_pages(path)}" for kind, path in created.items()]
    if problems:
        lines.append("Problems: " + "; ".join(problems))
    missing = [f for f in formats if f not in created]
    summary = "Tạo tài liệu — " + ", ".join(path.name for path in created.values())
    return ToolResult(
        content="\n".join(lines), ok=not missing, summary=summary[:160],
        data={"files": {kind: str(path) for kind, path in created.items()}, "problems": problems},
        sources=[ToolSource(title=path.name, path=str(path)) for path in created.values()],
    )


MAKE_DOCUMENT = Tool(
    rate_limit=(10, 60.0),
    group="files",
    name="make_document",
    description=(
        "Create a finished document from Markdown in the workspace (documents/<date>-<title>/). Formats: "
        "pdf (styled, via Typst), md, docx (Word), tex (LaTeX source), latex_pdf (LaTeX compiled with tectonic), "
        "typ (Typst source); default pdf+md. Markdown supports headings, lists, tables, $math$/$$math$$, links and "
        "images. For figures, first draw them with run_python (matplotlib, savefig PNG at dpi 200 in the workspace), "
        "then reference them as ![Caption](path). ```chart blocks become data tables. Use it when the user asks for "
        "a file (PDF, Word, LaTeX, report, plan, CV…), not for ordinary answers."
    ),
    parameters={
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "document title (also the file name)"},
            "markdown": {"type": "string", "description": "the full document body in Markdown, without the title"},
            "formats": {"type": "array", "items": {"type": "string", "enum": list(FORMATS)}},
        },
        "required": ["title", "markdown"],
    },
    handler=make_document, label="Tạo tài liệu",
)

DOCUMENT_TOOLS = (MAKE_DOCUMENT,)
