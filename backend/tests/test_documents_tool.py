import asyncio
import json
import shutil
import struct
import zlib
from pathlib import Path

import pytest

from app.services.numeric_grounding import ground_answer_numbers, mask_visual_layout
from app.tools.documents import build_document, chart_to_table, make_document, _binary
from app.tools.registry import ToolContext


def png(path: Path) -> Path:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * 4 for _ in range(4))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return path


CHART = {"type": "bar", "title": "Gain", "x": {"label": "Method", "categories": ["PPO", "SAC"]},
         "y": {"unit": "%"}, "series": [{"name": "VisDrone", "data": [7.4, 25.7]}, {"name": "UAVDT", "data": [6.9]}]}


def test_chart_blocks_become_tables_that_keep_every_value():
    table = chart_to_table(json.dumps(CHART))
    assert "| Method | VisDrone (%) | UAVDT (%) |" in table
    assert "| PPO | 7.4 | 6.9 |" in table and "| SAC | 25.7 | — |" in table
    scatter = chart_to_table(json.dumps({"type": "scatter", "series": [{"name": "A", "data": [{"x": 1, "y": 2, "label": "p"}]}]}))
    assert "| A | p | 1 | 2 |" in scatter
    assert chart_to_table("{not json").startswith("```")


def test_markdown_document_copies_images_and_refuses_secrets(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    png(workspace / "fig.png")
    markdown = "## Intro\n\n![A figure](fig.png)\n\n![Missing](nope.png)\n\n![Remote](https://example.org/x.png)\n"
    created, problems = build_document(title="Plan đề tài", markdown=markdown, formats=["md"],
                                       folder=workspace / "documents" / "d", workspace=workspace)
    text = created["md"].read_text(encoding="utf-8")
    assert created["md"].name == "plan-de-tai.md"
    assert "![A figure](assets/fig.png)" in text and (workspace / "documents/d/assets/fig.png").is_file()
    assert 'title: "Plan đề tài"' in text
    assert any("nope.png" in p for p in problems) and any("remote image" in p for p in problems)


@pytest.mark.skipif(not (_binary("pandoc") and _binary("typst")), reason="pandoc/typst not installed")
def test_pdf_docx_and_typst_are_built(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    png(workspace / "fig.png")
    markdown = ("## Tóm tắt\n\nHàm mục tiêu $J(\\theta)=\\mathbb{E}[r]$.\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n"
                "![Hình minh hoạ](fig.png)\n\n```chart\n" + json.dumps(CHART) + "\n```\n")
    created, problems = build_document(title="Báo cáo thử", markdown=markdown, formats=["pdf", "docx", "typ"],
                                       folder=workspace / "documents" / "d", workspace=workspace)
    assert problems == []
    assert created["pdf"].read_bytes().startswith(b"%PDF") and created["docx"].stat().st_size > 0
    typ = created["typ"].read_text(encoding="utf-8")
    assert "#set table(" in typ and "VisDrone" in typ and "assets/fig.png" in typ
    assert "justify: false" in typ
    # Section numbering starts at 1: the "##" sections were lifted to level 1.
    assert "= Tóm tắt" in typ and "== Tóm tắt" not in typ


def test_tool_validates_input_and_reports_files(tmp_path):
    context = ToolContext(run_id="r", conversation_id="c", workspace=tmp_path / "ws")
    bad = asyncio.run(make_document({"title": "x", "markdown": "y", "formats": ["exe"]}, context))
    assert not bad.ok and "Unknown format" in bad.content
    assert not asyncio.run(make_document({"title": "", "markdown": "y"}, context)).ok
    result = asyncio.run(make_document({"title": "Ghi chú", "markdown": "Nội dung", "formats": ["md"]}, context))
    assert result.ok and result.sources[0].path.endswith(".md")
    if _binary("pandoc") and _binary("typst"):
        pdf = asyncio.run(make_document({"title": "Ghi chú", "markdown": "Nội dung", "formats": ["pdf"]}, context))
        assert pdf.ok and "(1 page)" in pdf.content
    assert Path(result.data["files"]["md"]).is_relative_to((tmp_path / "ws" / "documents").resolve())


def test_visual_layout_is_masked_but_chart_values_stay():
    answer = ('Hi 42\n```svg\n<svg width="520"><rect x="10"/><text>27.6 ep</text></svg>\n```\n'
              '```chart\n{"y":{"min":0,"max":40},"reference":{"x":0,"y":0},"series":[{"data":[7.4,19]}]}\n```\n')
    masked = mask_visual_layout(answer)
    assert len(masked) == len(answer)
    assert "520" not in masked and '"10"' not in masked and "27.6 ep" in masked
    assert "40" not in masked and "[7.4,19]" in masked
    grounded = ground_answer_numbers(answer, [{"content": "42 and 27.6 and 7.4 and 19", "document_id": "d"}])
    assert not grounded.unsupported


def test_workspace_file_serves_documents_but_not_outside_files(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.agent.routes import router
    from app.core.config import Settings, get_settings

    settings = Settings(data_dir=tmp_path / "runtime", assistant_workspace=tmp_path / "ws")
    (tmp_path / "ws" / "documents").mkdir(parents=True)
    pdf = tmp_path / "ws" / "documents" / "a.pdf"
    pdf.write_bytes(b"%PDF-1.7 test")
    (tmp_path / "ws" / ".secret").mkdir()
    (tmp_path / "ws" / ".secret" / "k.md").write_text("x")
    (tmp_path / "ws" / "x.svg").write_text("<svg/>")
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"%PDF")
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_settings] = lambda: settings
    api = TestClient(app)
    prefix = router.prefix
    opened = api.get(f"{prefix}/workspace-file", params={"path": str(pdf)})
    assert opened.status_code == 200 and opened.headers["content-disposition"].startswith("inline")
    downloaded = api.get(f"{prefix}/workspace-file", params={"path": str(pdf), "download": "true"})
    assert downloaded.headers["content-disposition"].startswith("attachment")
    assert api.get(f"{prefix}/workspace-file", params={"path": str(outside)}).status_code == 403
    assert api.get(f"{prefix}/workspace-file", params={"path": str(tmp_path / "ws/.secret/k.md")}).status_code == 404
    svg = api.get(f"{prefix}/workspace-file", params={"path": str(tmp_path / "ws/x.svg")})
    assert "sandbox" in svg.headers["content-security-policy"]


def test_prompt_icon_list_matches_the_app_icons():
    import re as _re

    from app.agents.graph import SVG_ICONS, VISUALS_GUIDE

    source = (Path(__file__).resolve().parents[2] / "apps/desktop/src/components/chat/visuals/icons.ts").read_text()
    body = source[source.index("export const ICONS"):source.index("export const ICON_NAMES")]
    assert tuple(_re.findall(r"^  (\w+): `", body, _re.MULTILINE)) == SVG_ICONS
    assert all(name in VISUALS_GUIDE for name in SVG_ICONS)


def test_report_diagram_icons_draw_the_same_pictures_as_the_app():
    """svg_icons.py is a copy of icons.ts (reports are drawn server-side); the two stay equal."""
    import re as _re

    from app.agents.graph import SVG_ICONS
    from app.agents.svg_icons import ICONS

    source = (Path(__file__).resolve().parents[2] / "apps/desktop/src/components/chat/visuals/icons.ts").read_text()
    constants = dict(_re.findall(r'const (\w+) = "([^"]*)";', source))
    constants["stroke"] = _re.search(r"const stroke = `([^`]*)`;", source).group(1)

    def expand(text):
        for _ in range(2):                                     # stroke itself uses ${INK}
            text = _re.sub(r"\$\{(\w+)\}", lambda m: constants[m.group(1)], text)
        return " ".join(text.split())

    app_icons = {name: expand(body) for name, body in _re.findall(r"^  (\w+): `([^`]*)`", source, _re.MULTILINE)}
    assert ICONS == app_icons and tuple(ICONS) == SVG_ICONS
