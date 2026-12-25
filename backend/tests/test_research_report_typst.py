from copy import deepcopy
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess

import pytest

from app.agents.research_report_math import typst_string
from app.agents.research_report_render import math_markdown, render, render_typst, source_anchor, typst_text
from app.agents.research_synthesis import Synthesis


@pytest.fixture
def report_input():
    card = dict(id="c", source_id="s", quote="Original evidence", locator="page", provenance=[dict(asset_id="asset", origin="native_caption")])
    block = dict(text=r"Relation $a < b$ and $a<b \land c>d$ and $x_1 = \frac{a}{b}$", kind="finding", card_ids=["c"])
    return dict(run=dict(question="Báo cáo nghiên cứu", language="vi", stop_reason="budget"),
        result=Synthesis([dict(title="Kết quả nguồn", blocks=[block], tables=[dict(columns=["Quan hệ", "Bối cảnh"],
            rows=[dict(cells=[r"$$c > d$$", "Nguồn gốc"], card_ids=["c"])])])], [deepcopy(block)], [], "partial"),
        cards=[card], sources=[dict(id="s", label="W1", title="Nguồn Việt", url="https://example.org/paper", content_status="abstract_only")],
        images={"asset": "assets/aa.png"})


@pytest.mark.parametrize("language, status, expected", [
    ("en", "interim", "Verification status: interim."),
    ("en", "partial", "Verification status: partial."),
    ("en", "verified", "Verification status: verified."),
    ("en", "pending-review", "Verification status: pending-review."),
    ("vi", "interim", "Trạng thái kiểm chứng: tạm thời."),
    ("vi", "partial", "Trạng thái kiểm chứng: kiểm chứng một phần."),
    ("vi", "verified", "Trạng thái kiểm chứng: đã kiểm chứng."),
    ("vi", "pending-review", "Trạng thái kiểm chứng: pending-review."),
])
def test_verification_status_in_typst(report_input, language, status, expected):
    report_input["run"]["language"] = language
    report_input["result"].status = status
    assert f'#text("{expected}")' in render_typst(**report_input).splitlines()


@pytest.mark.parametrize("spacing", ["  ", "\t", " \t "])
def test_typst_whitespace_after_math(spacing):
    display = "$$x$$" + spacing + "Next"
    assert typst_text(display, math=True).endswith('#mitex("x")#text("Next")')
    assert typst_text(display + " $y$", math=True, emphasis=True).endswith(
        '#mitex("x")#text("Next ")#mi("y")')
    assert math_markdown(display) == display
    assert typst_text("$x$ Next", math=True).endswith('#mi("x")#text(" Next")')
    paragraph = "\n\n Next"
    assert typst_text("$$x$$" + spacing + paragraph, math=True).endswith(
        '#mitex("x")' + typst_text(paragraph))
    rejected = r"$$\unknown{x}$$"
    assert typst_text(rejected + spacing + "Next", math=True).endswith(
        typst_text(rejected) + typst_text(spacing + "Next"))


@pytest.mark.parametrize("trailing", ["", "  ", "\t"])
def test_typst_citation_after_terminal_display_math(report_input, trailing):
    report_input["result"].overview[0]["text"] = "Relation $$x$$" + trailing
    typ = render_typst(**report_input)
    target = source_anchor("s")
    assert f'#mitex("x") #text(size: 0.85em, fill: rgb("#2f5d9a"))[#link(label("{target}"))' in typ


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
    assert "#table(columns: (1.3fr, 1fr, 0.7fr)" in typ
    assert typ.index("#table(") < typ.index("#figure(") < typ.index("Giới hạn")
    assert md.index("| Quan hệ") < md.index("assets/aa.png") < md.index("Giới hạn")
    assert "Hình 1. — Nguồn: " in typ and "*Hình 1.* — Nguồn: [W1]" in md
    target = source_anchor("s")
    assert f"[W1](#{target})" in md and f'<a id="{target}"></a>' in md
    assert f'#link(label("{target}"))' in typ and '#link("https://example.org/paper")' in typ


@pytest.mark.parametrize("url", ['file:///etc/passwd', 'https://user:secret@example.org', 'library:/tmp/cache.pdf'])
def test_only_safe_source_urls_become_typst_links(report_input, url):
    report_input["sources"][0]["url"] = url
    typ = render_typst(**report_input)
    assert '#link(' + typst_string(url) not in typ
    assert "secret" not in typ and "/etc/passwd" not in typ and "/tmp/cache" not in typ


class AppReport(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.tags, self.links, self.anchors, self.formulas, self.text = [], [], [], [], []
        self.formula = None
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        attrs = dict(attrs)
        if tag == "a":
            self.links.append(attrs.get("href"))
            self.anchors.append(attrs.get("id"))
        if tag == "annotation" and attrs.get("encoding") == "application/x-tex":
            self.formula = ""

    def handle_data(self, data):
        self.text.append(data)
        if self.formula is not None:
            self.formula += data

    def handle_endtag(self, tag):
        if tag == "annotation" and self.formula is not None:
            self.formulas.append(self.formula)
            self.formula = None


def render_in_app(content):
    """Execute the actual TSX component and React renderer, without a live app."""
    desktop = Path(__file__).resolve().parents[2] / "apps/desktop"
    script = r"""
const fs = require("node:fs");
const path = require("node:path");
const Module = require("node:module");
const ts = require("typescript");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const filename = path.resolve("src/components/chat/MarkdownBlock.tsx");
const compiled = ts.transpileModule(fs.readFileSync(filename, "utf8"), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022, esModuleInterop: true }
});
const component = new Module(filename);
component.filename = filename;
component.paths = Module._nodeModulePaths(path.dirname(filename));
component._compile(compiled.outputText, filename);
process.stdout.write(renderToStaticMarkup(React.createElement(component.exports.MarkdownBlock, {
  content: JSON.parse(fs.readFileSync(0, "utf8"))
})));
"""
    result = subprocess.run(["node", "-e", script], cwd=desktop, input=json.dumps(content),
                            text=True, capture_output=True, check=True, timeout=20)
    return result.stdout


@pytest.mark.parametrize("formula", ["$|x|$", "$$|x_1| < y\n+ z$$", r"$a<b \land c>d$ and $|z|$",
                                      "$$a<b\\land\nc>d$$", r"$|x|$ $y$", r"$\|x\|$", r"$x\!+y$ $|z|$"])
def test_math_pipes_and_newlines_survive_markdown_tables(report_input, formula):
    report_input["result"].sections[0]["tables"][0]["rows"][0]["cells"][0] = formula
    # Force the generated table representation even for comparison-only cells.
    report_input["result"].sections[0]["tables"][0]["rows"][0]["cells"][1] = '$|z|$ & <script> "quoted"'
    md, _, _ = render(**report_input)
    assert "<table>" in md and formula in md
    markup = render_in_app(md)
    app = AppReport(markup)
    assert app.tags.count("table") == 1 and app.tags.count("th") == 3 and app.tags.count("td") == 3
    from app.agents.research_report_math import scan
    assert all(span.body in app.formulas for span in scan(formula))
    assert "script" not in app.tags and '<script> "quoted"' in "".join(app.text)
    target = source_anchor("s")
    assert "#" + target in app.links and target in app.anchors and "claim-3" in app.anchors


@pytest.mark.parametrize("cell", ['<img src="x" onerror="alert(1)">', '<script>alert(1)</script>',
                                  '<a href="javascript:alert(1)">click</a>', '<a href="https://evil">click</a>',
                                  '<span style="color:red">text</span>', '<table><tr><td>nested</td></tr></table>'])
def test_app_report_table_rejects_arbitrary_html(cell):
    md = '<table>\n<tr><th>Column</th></tr>\n<tr><td>' + cell + '</td></tr>\n</table>'
    app = AppReport(render_in_app(md))
    assert "table" not in app.tags and "script" not in app.tags and "img" not in app.tags
    assert not any(app.links)


def test_app_generated_table_decodes_prose_without_changing_math_or_running_html():
    md = ('<table>\n<tr><th>A &amp; B $metadata$</th></tr>\n<tr><td>'
          '&lt;img src=x&gt; &#36;literal &#x27;text&#x27; '
          '$$\\begin{matrix}a &amp; b \\\\ c & d\\end{matrix}$$'
          '</td></tr>\n</table>')
    markup = render_in_app(md)
    app = AppReport(markup)
    assert app.tags.count("table") == 1 and "img" not in app.tags
    assert '$literal' in markup and '$metadata$' in markup and '&lt;img src=x&gt;' in markup
    assert app.formulas == [r'\begin{matrix}a &amp; b \\ c & d\end{matrix}']


def test_unsupported_and_unbalanced_math_is_literal(report_input):
    text = r'$\unknown{x}$ and $\frac{x}{$ and $unclosed'
    report_input["result"].sections[0]["blocks"][0]["text"] = text
    typ = render_typst(**report_input)
    assert '#text(' + typst_string(r'$\unknown{x}$') + ')' in typ
    assert '#text("$unclosed")' in typ
    assert '#mi("\\\\unknown' not in typ


def test_figures_carry_the_papers_caption_and_a_link_to_its_page(report_input):
    report_input["sources"][0].update(url="https://arxiv.org/abs/2309.16713")
    report_input["cards"][0]["provenance"][0]["page"] = 4
    report_input["figures"] = {"asset": dict(page=4, caption=(
        "Fig. 3: Double-agent policy generation model. continuous action space, respectively. Given the state"))}
    md, _, _ = render(**report_input)
    typ = render_typst(**report_input)
    page_link = "https://arxiv.org/pdf/2309.16713#page=4"
    assert "*Hình 1. Fig. 3: Double-agent policy generation model.*" in md and "continuous action" not in md
    assert f"[W1 tr. 4](<{page_link}>)" in md                  # the figure and claim citations open page 4
    assert md.count(page_link) >= 2
    assert "Fig. 3: Double-agent policy generation model." in typ and f'#link("{page_link}")' in typ


@pytest.mark.parametrize("raw, expected", [
    ("Fig. 1: UA V-assisted semantic data collection in remote area. II. S YSTEM MODEL As shown in Fig. 1,N",
     "Fig. 1: UA V-assisted semantic data collection in remote area."),
    ("Figure 2. Results of Smith et al. on CIFAR-10 vs. the baseline. research revealed that",
     "Figure 2. Results of Smith et al. on CIFAR-10 vs. the baseline."),
    ("Fig. 1. System model. collects and processes the computation tasks", "Fig. 1. System model."),
    ("Fig. 4. Variations of HSSE and ST under different algorithms Figure 3 shows the training rewards.",
     "Fig. 4. Variations of HSSE and ST under different algorithms"),
    ("", ""),
])
def test_caption_keeps_the_papers_sentence_not_the_body_text(raw, expected):
    from app.agents.research_report_render import clean_caption
    assert clean_caption(raw) == expected


def test_page_links_only_for_pdfs_and_safe_urls():
    from app.agents.research_report_render import page_url
    assert page_url(dict(url="https://arxiv.org/abs/1"), 3) == "https://arxiv.org/pdf/1#page=3"
    assert page_url(dict(url="https://x.org/a", pdf_url="https://x.org/a.pdf"), 2) == "https://x.org/a.pdf#page=2"
    assert page_url(dict(url="https://x.org/article"), 2) == "https://x.org/article"
    assert page_url(dict(url="javascript:alert(1)"), 2) is None
