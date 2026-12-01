from copy import deepcopy

import pytest

from app.agents.research_report_math import typst_string
from app.agents.research_report_render import render, render_typst, source_anchor
from app.agents.research_synthesis import Synthesis


@pytest.fixture
def report_input():
    card = dict(id="c", source_id="s", quote="Original evidence", locator="page", provenance=[dict(asset_id="asset", origin="native_caption")])
    block = dict(text=r"Relation $a < b$ and $x_1 = \frac{a}{b}$", kind="finding", card_ids=["c"])
    return dict(run=dict(question="Báo cáo nghiên cứu", language="vi", stop_reason="budget"),
        result=Synthesis([dict(title="Kết quả nguồn", blocks=[block], tables=[dict(columns=["Quan hệ", "Bối cảnh"],
            rows=[dict(cells=[r"$$c > d$$", "Nguồn gốc"], card_ids=["c"])])])], [deepcopy(block)], [], "partial"),
        cards=[card], sources=[dict(id="s", label="W1", title="Nguồn Việt", url="https://example.org/paper", content_status="abstract_only")],
        images={"asset": "assets/aa.png"})


@pytest.mark.parametrize("value", ['#read("/etc/passwd")', '#import "evil.typ"', '@x <x> $ * _ ~ ` [ ] { } \\',
                                   '// comment\n/* comment */', '= heading\n- list\n+ list\n/ term: definition', '"\n\t\x00'])
def test_every_untrusted_field_is_data(report_input, value):
    data = report_input
    data["run"].update(question=value, stop_reason=value, brief=dict(further_directions=[value]))
    data["result"].sections[0].update(title=value)
    data["result"].sections[0]["blocks"][0]["text"] = value
    data["result"].overview[0]["text"] = value
    data["result"].sections[0]["tables"][0].update(columns=[value, value], rows=[dict(cells=[value, value], card_ids=["c"])])
    data["sources"][0].update(title=value, fetched_at=value, content_status=value, coverage=dict(detail=value))
    source = render_typst(**data, subquestions=[dict(id="q", text=value, status="pending")])
    assert source.count('#text(' + typst_string(value) + ')') >= 6
    # Formula scanning splits unmatched dollars into separately quoted data.
    assert '#mi(' not in source and '#mitex(' not in source
    assert '\n#read(' not in source and '\n#import "evil' not in source and '\n= heading' not in source
    assert source.count('<' + source_anchor("s") + '>') == 1


def test_format_parity_figures_sources_and_localization(report_input):
    md, _, used = render(**report_input)
    typ = render_typst(**report_input)
    for text in ["Kết quả", "Giới hạn bằng chứng và kiểm chứng", "Nguồn được trích dẫn", "chưa phải câu trả lời hoàn chỉnh", "Nguồn Việt", "[W1]"]:
        assert text in md and text in typ
    assert used == {"c"}
    assert r"$x_1 = \frac{a}{b}$" in md
    assert '#mi("a < b")' in typ and '#mitex("c > d")' in typ
    assert 'font: "Libertinus Serif", lang: "vi"' in typ and 'font: "New Computer Modern Math"' in typ
    assert "#table(columns: 3" in typ
    assert typ.index("#table(") < typ.index("#figure(") < typ.index("Giới hạn")
    assert md.index("| Quan hệ") < md.index("assets/aa.png") < md.index("Giới hạn")
    assert "Hình được trích dẫn đã giữ lại — [W1]" in typ
    target = source_anchor("s")
    assert f"[W1](#{target})" in md and f'<a id="{target}"></a>' in md
    assert f'#link(label("{target}"))' in typ and '#link("https://example.org/paper")' in typ


@pytest.mark.parametrize("url", ['file:///etc/passwd', 'https://user:secret@example.org', 'library:/tmp/cache.pdf'])
def test_only_safe_source_urls_become_typst_links(report_input, url):
    report_input["sources"][0]["url"] = url
    typ = render_typst(**report_input)
    assert '#link(' + typst_string(url) not in typ
    assert "secret" not in typ and "/etc/passwd" not in typ and "/tmp/cache" not in typ


def test_math_pipes_and_newlines_survive_markdown_tables(report_input):
    formula = "$$|x_1| < y\n+ z$$"
    report_input["result"].sections[0]["tables"][0]["rows"][0]["cells"][0] = formula
    md, _, _ = render(**report_input)
    assert "<table>" in md and formula in md


def test_unsupported_and_unbalanced_math_is_literal(report_input):
    text = r'$\unknown{x}$ and $\frac{x}{$ and $unclosed'
    report_input["result"].sections[0]["blocks"][0]["text"] = text
    typ = render_typst(**report_input)
    assert '#text(' + typst_string(r'$\unknown{x}$') + ')' in typ
    assert '#text("$unclosed")' in typ
    assert '#mi("\\\\unknown' not in typ
