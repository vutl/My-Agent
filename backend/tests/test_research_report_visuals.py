import json
import re

import pytest

from app.agents.research_report_render import render, render_typst
from app.agents.research_report_visuals import (
    VisualContractError, cell_value, chart_spec, chart_svg, diagram_mermaid, diagram_svg, diagram_text, parse_chart,
    parse_diagram,
)
from app.agents.research_synthesis import Synthesis, draft_items, inventory

CARDS = [
    dict(id="a", source_id="s1", quote="PPO reached 75.3% accuracy on the UAV benchmark.", locator="p1"),
    dict(id="b", source_id="s2", quote="SAC reached 81.2 ± 0.4% accuracy on the UAV benchmark.", locator="p2"),
    dict(id="c", source_id="s3", quote="The UAV encodes semantic features, sends them over the channel, and the base station decodes them.", locator="p3"),
]
SOURCES = [dict(id=f"s{i}", label=f"W{i}", title=f"Paper {i}", url=f"https://arxiv.org/abs/2401.0000{i}") for i in (1, 2, 3)]
TABLE = {"columns": ["Method", "Accuracy (%)", "Source note"],
         "rows": [{"cells": ["PPO", "75.3%", "UAV benchmark"], "card_ids": ["a"]},
                  {"cells": ["SAC", "81.2 ± 0.4", "UAV benchmark"], "card_ids": ["b"]}],
         "chart": {"type": "bar", "category_column": 0, "value_columns": [1], "title": "Accuracy", "unit": "%"}}
DIAGRAM = {"title": "Semantic UAV link", "kind": "finding", "card_ids": ["c"],
           "nodes": [{"id": "U", "label": "UAV semantic encoder"}, {"id": "C", "label": "Wireless channel"},
                     {"id": "B", "label": "Base station decoder"}],
           "edges": [{"from": "U", "to": "C"}, {"from": "C", "to": "B", "label": "features"}]}


def cards():
    return inventory(CARDS)


def test_cell_values_take_only_a_single_measurement():
    assert cell_value("75.3%") == 75.3 and cell_value("81.2 ± 0.4") == 81.2 and cell_value("$12.4$ dB") == 12.4
    assert cell_value("−3,5") == -3.5
    assert cell_value("n/a") is None and cell_value("3 of 5 runs") is None


def test_chart_requests_are_bounded_and_carry_no_numbers():
    columns = TABLE["columns"]
    assert parse_chart(TABLE["chart"], columns)["values"] == [1]
    for bad in [{"type": "pie", "category_column": 0, "value_columns": [1]},
                {"type": "bar", "category_column": 0, "value_columns": [0]},
                {"type": "bar", "category_column": 0, "value_columns": [5]},
                {"type": "scatter", "category_column": 0, "value_columns": [1]},
                {"type": "bar", "category_column": 0, "value_columns": [1], "title": "Up to 99% better"},
                {"type": "bar", "category_column": 0, "value_columns": [1], "title": "<script>"}]:
        with pytest.raises(VisualContractError):
            parse_chart(bad, columns)


def test_chart_values_come_only_from_accepted_rows():
    chart = parse_chart(TABLE["chart"], TABLE["columns"])
    spec = chart_spec(TABLE, chart)
    assert spec["x"]["categories"] == ["PPO", "SAC"] and spec["series"][0]["data"] == [75.3, 81.2]
    # One accepted row is not a comparison: no chart.
    assert chart_spec({**TABLE, "rows": TABLE["rows"][:1]}, chart) is None
    svg = chart_svg(spec)
    assert svg.startswith("<svg") and "75.3" in svg and "<script" not in svg


def test_draft_items_review_diagrams_and_keep_chart_requests():
    draft = {"blocks": [], "tables": [TABLE], "diagrams": [DIAGRAM]}
    items, tables, rejected = draft_items(draft, cards())
    assert rejected == []
    assert tables[0]["chart"]["type"] == "bar"
    diagram = next(item for item in items if item["id"] == "d0")
    assert diagram["text"].startswith("Semantic UAV link: UAV semantic encoder → Wireless channel")
    assert diagram["card_ids"] == ["c"] and diagram["diagram"]["edges"][1]["label"] == "features"


def test_bad_visuals_are_rejected_without_losing_the_table():
    bad_chart = {**TABLE, "chart": {"type": "bar", "category_column": 9, "value_columns": [1]}}
    invented = {**DIAGRAM, "nodes": [{"id": "U", "label": "UAV saves 42% energy"}, {"id": "B", "label": "Base"}],
                "edges": [{"from": "U", "to": "B"}]}
    items, tables, rejected = draft_items({"blocks": [], "tables": [bad_chart], "diagrams": [invented]}, cards())
    assert "chart" not in tables[0] and len(tables[0]["rows"]) == 2
    reasons = {r["id"]: r["reason"] for r in rejected}
    assert "t0chart" in reasons and "Number absent" in reasons["d0"]
    with pytest.raises(VisualContractError):
        parse_diagram({**DIAGRAM, "edges": [{"from": "U", "to": "Z"}]})


def report(language="vi"):
    items, tables, _ = draft_items({"blocks": [], "tables": [TABLE], "diagrams": [DIAGRAM]}, cards())
    diagram = next(item for item in items if item["id"] == "d0")
    section = dict(id="q1", title="Results", blocks=[diagram], tables=tables)
    return dict(run=dict(question="UAV question", language=language, stop_reason="budget"),
                result=Synthesis([section], [], [], "partial"), cards=CARDS, sources=SOURCES)


def test_report_markdown_has_drawable_blocks_and_captions():
    md, _, used = render(**report())
    assert used == {"a", "b", "c"}
    chart = json.loads(re.search(r"```chart\n(.*?)\n```", md, re.S).group(1))
    assert chart["series"][0]["data"] == [75.3, 81.2]
    assert "```mermaid\nflowchart LR" in md and 'C -->|"features"| B' in md
    assert "*Hình 1. Semantic UAV link* — sơ đồ Aya tổng hợp từ các nguồn được trích: [W3]" in md
    assert "*Hình 2. Accuracy* — Aya vẽ từ bảng đã kiểm chứng ở trên" in md


def test_diagram_layout_handles_cycles():
    diagram = parse_diagram({"title": "Loop", "nodes": [{"id": "A", "label": "Agent"}, {"id": "E", "label": "Environment"}],
                             "edges": [{"from": "A", "to": "E", "label": "action"}, {"from": "E", "to": "A", "label": "reward"}]})
    svg = diagram_svg(diagram)
    assert svg.count("<path d=") == 3 and " C" in svg     # the back edge curves around the side
    assert diagram_mermaid(diagram).splitlines()[0] == "flowchart LR"


def test_visuals_step_adds_reviewed_tables_and_diagrams_to_sections():
    import asyncio
    from types import SimpleNamespace

    from app.agents.research_synthesis import synthesize
    from test_research_synthesis import CARDS as PUMP_CARDS, MemoryCheckpoint, Model, SOURCES as PUMP_SOURCES

    class VisualModel(Model):
        async def __call__(self, role, data, schema):
            if role == "report_visuals":
                self.calls.append((role, data))
                section = data["sections"][0]["id"]
                return dict(blocks=[dict(text="Prose is not allowed here.", kind="finding", card_ids=["a"])],
                            tables=[dict(section_id=section, columns=["Pump", "Condition", "Power"],
                                         rows=[dict(cells=["A", "cold weather", "42 watts"], card_ids=["a"]),
                                               dict(cells=["B", "warm weather", "42 watts"], card_ids=["b"])],
                                         chart=dict(type="bar", category_column=0, value_columns=[2], title="Power", unit="W"))],
                            diagrams=[dict(section_id="unknown", title="Pump test", kind="finding", card_ids=["a"],
                                           nodes=[dict(id="P", label="Pump A"), dict(id="C", label="Cold weather test")],
                                           edges=[dict(**{"from": "P", "to": "C"})]),
                                      dict(title="Bad", card_ids=["a"], nodes=[dict(id="X", label="Pump uses 99 watts"),
                                                                              dict(id="Y", label="Y")],
                                           edges=[dict(**{"from": "X", "to": "Y"})])])
            return await super().__call__(role, data, schema)

    model = VisualModel()
    policy = SimpleNamespace(primary_capacity=2, comparison_capacity=0, outline_mode="model", overview_mode="model",
                             concurrency=2, visuals=True, model_policy={})
    result = asyncio.run(synthesize(question="Which pump should I choose for cold weather?", language="en", cards=PUMP_CARDS,
                                    sources=PUMP_SOURCES, max_sections=2, call=model, checkpoint=MemoryCheckpoint(),
                                    check=lambda: None, policy=policy))
    roles = [role for role, _ in model.calls]
    assert roles.index("report_visuals") < roles.index("report_overview")
    section = result.sections[0]
    added = [t for t in section["tables"] if t.get("chart")]
    assert len(added) == 1 and [r["cells"][0] for r in added[0]["rows"]] == ["A", "B"] and "target" not in added[0]
    diagrams = [b for b in section["blocks"] if b.get("diagram")]
    assert len(diagrams) == 1 and diagrams[0]["section_title"] == section["title"]
    assert not any(b["text"] == "Prose is not allowed here." for s in result.sections for b in s["blocks"])
    visuals = result.coverage["visuals"]
    assert visuals["added"] == 2 and any(r["id"] == "d1" for r in visuals["rejected"])
    assert not any(r.get("id") == "d1" for r in result.rejected)   # optional: never makes the report partial


def test_visuals_step_chooses_which_paper_figures_are_shown():
    """Figures of cited papers are offered by their own caption, card-cited and system-model figures first."""
    import asyncio
    from copy import deepcopy
    from types import SimpleNamespace

    from app.agents.research_synthesis import synthesize
    from test_research_synthesis import CARDS as PUMP_CARDS, MemoryCheckpoint, Model, SOURCES as PUMP_SOURCES

    cards = deepcopy(PUMP_CARDS)
    cards[1]["provenance"] = [dict(origin="native_caption", asset_id="fig-b", source_id="s2", page=6)]
    figures = [dict(id="fig-a", source_id="s1", page=3, caption="Fig. 3. System model of the pump loop"),
               dict(id="fig-b", source_id="s2", page=6, caption="Fig. 6. Flow versus head"),
               dict(id="fig-r", source_id="s1", page=8, caption="Fig. 8. Efficiency over time"),
               dict(id="fig-x", source_id="s1", page=2, caption="Page 2 visual fallback"),
               dict(id="fig-u", source_id="uncited", page=1, caption="Fig. 1. Architecture"),
               dict(id="fig-s", source_id="s1", page=4, caption="Fig. 4. Overview of the framework", width=592, height=160)]
    seen = {}

    class Picker(Model):
        async def __call__(self, role, data, schema):
            if role == "report_visuals":
                seen["figures"] = data["figures"]
                return dict(blocks=[], tables=[], diagrams=[],
                            figures=[{"id": "fig-a", "section_id": "nowhere"}, "not-offered"])
            return await super().__call__(role, data, schema)

    policy = SimpleNamespace(primary_capacity=2, comparison_capacity=0, outline_mode="model", overview_mode="model",
                             concurrency=2, visuals=True, model_policy={})
    result = asyncio.run(synthesize(question="Which pump?", language="en", cards=cards, sources=PUMP_SOURCES, max_sections=2,
                                    call=Picker(), checkpoint=MemoryCheckpoint(), check=lambda: None, policy=policy,
                                    figures=figures))
    offered = [f["id"] for f in seen["figures"]]
    # card-cited, then system model; no fallback crop, no sliver crop (592×160), no uncited paper
    assert offered == ["fig-b", "fig-a", "fig-r"]
    assert seen["figures"][1]["source"] == "Pump manual" and seen["figures"][1]["caption"].startswith("Fig. 3")
    assert result.coverage["figures_selected"] == ["fig-a"]
    # An unknown section falls back to the first section citing the figure's paper.
    sections_citing_s1 = seen["figures"][1]["section_ids"]
    assert result.coverage["figure_sections"] == {"fig-a": sections_citing_s1[0]}


def test_placed_paper_figure_follows_the_first_paragraph_citing_its_paper():
    from app.agents.research_report_render import render
    from app.agents.research_synthesis import Synthesis

    sources = [dict(id="s1", label="W1", title="Pump manual", url="https://example.org/pump.pdf", kind="pdf",
                    status="read", content_status="full_text"),
               dict(id="s2", label="W2", title="Other", url="https://example.org/other", kind="web", status="read")]
    cards = [dict(id="c1", source_id="s1", claim="Pumps loop.", quote="the pump loop", locator="p. 3"),
             dict(id="c2", source_id="s2", claim="Other.", quote="other", locator="")]
    section = dict(id="q1", title="How it works", blocks=[
        dict(text="Other first.", kind="finding", card_ids=["c2"]),
        dict(text="The loop.", kind="finding", card_ids=["c1"]),
        dict(text="Closing.", kind="finding", card_ids=["c2"])], tables=[])
    result = Synthesis([section], [], [], "verified", coverage={"figure_sections": {"fig-a": "q1"}})
    text, _evidence, _used = render(run=dict(question="Q", language="en"), result=result, cards=cards, sources=sources,
                                    images={"fig-a": "assets/" + "a" * 64 + ".png"},
                                    figures={"fig-a": dict(caption="Fig. 3. System model", page=3, source_id="s1")})
    assert text.index("The loop.") < text.index("Fig. 3. System model") < text.index("Closing.")
    caption_line = next(line for line in text.splitlines() if line.startswith("*") and "Fig. 3. System model" in line)
    assert "[W1" in caption_line


def test_diagram_nodes_can_carry_pictograms():
    diagram = parse_diagram({"title": "UAV-MEC", "nodes": [{"id": "U", "label": "UAV", "icon": "drone"},
                                                           {"id": "G", "label": "Ground users", "icon": "people"},
                                                           {"id": "S", "label": "Scheduler", "icon": "not-an-icon"}],
                             "edges": [{"from": "G", "to": "U", "label": "offload"}, {"from": "U", "to": "S"}]})
    assert diagram["icons"] == {"U": "drone", "G": "people"}       # unknown icons are dropped, the node stays
    svg = diagram_svg(diagram)
    assert svg.count("<g transform=") == 2 and "<use" not in svg   # inline drawing: no sanitiser-dependent refs
    assert "Ground users" in svg and "Scheduler" in svg
    assert "icon" not in diagram_text(diagram)                    # the reviewed claim is labels and edges only


def test_layer_skipping_edges_go_around_the_boxes_between():
    diagram = parse_diagram({"title": "SDN", "nodes": [{"id": "S", "label": "UAV source"}, {"id": "R", "label": "Relay"},
                                                        {"id": "C", "label": "SDN controller"}],
                             "edges": [{"from": "C", "to": "S", "label": "control"}, {"from": "S", "to": "R"},
                                       {"from": "C", "to": "R", "label": "control"}]})
    svg = diagram_svg(diagram)
    def bulges(line):
        numbers = [float(v) for v in re.findall(r"-?\d+\.\d", line.split('d="')[1].split('"')[0])]
        return " C" in line and len({numbers[0], numbers[2], numbers[4], numbers[6]}) > 1 and numbers[2] < numbers[0]
    curves = [line for line in svg.splitlines() if "<path d=\"M" in line and bulges(line)]
    assert len(curves) == 1                       # controller → relay skips a layer: around the left side
    view = [float(v) for v in svg.split('viewBox="')[1].split('"')[0].split()]
    assert view[0] < -40                          # the canvas grew to the left for the curve and its label


@pytest.mark.parametrize("proposed,kept", [
    ("Fig. 1: A UAV-assisted semantic communication network", True),       # cut where the caption ends
    ("Fig. 1:  a uav-assisted semantic  communication network", True),     # spacing and case do not matter
    ("Fig. 1: A UAV-assisted network for semantic communication", False),  # rewritten: not a prefix
    ("Fig. 1", False),                                                     # names nothing
    ("A UAV-assisted semantic communication network", False),              # lost its label
])
def test_a_trimmed_caption_must_be_the_start_of_the_parsed_one(proposed, kept):
    from app.agents.research_synthesis import caption_prefix
    parsed = ("Fig. 1: A UAV-assisted semantic communication network transmit beamforming, and trajectory. "
              "The joint optimization of semantic extraction and UAVs' trajectories enables ...")
    result = caption_prefix(parsed, proposed)
    assert (result is not None) is kept
    if kept:
        assert result == "Fig. 1: A UAV-assisted semantic communication network"   # the parsed text, not the model's


def test_report_shows_the_trimmed_caption_of_a_chosen_figure():
    import asyncio
    from copy import deepcopy
    from types import SimpleNamespace

    from app.agents.research_synthesis import synthesize
    from test_research_synthesis import CARDS as PUMP_CARDS, MemoryCheckpoint, Model, SOURCES as PUMP_SOURCES

    parsed = "Fig. 3. System model of the pump loop. II. RELATED WORK Prior pumps used ..."

    class Picker(Model):
        async def __call__(self, role, data, schema):
            if role == "report_visuals":
                return dict(blocks=[], tables=[], diagrams=[], figures=[
                    {"id": "fig-a", "caption": "Fig. 3. System model of the pump loop."},
                    {"id": "fig-r", "caption": "Fig. 8. Efficiency improved by 40% over time"}])   # invented: dropped
            return await super().__call__(role, data, schema)

    policy = SimpleNamespace(primary_capacity=2, comparison_capacity=0, outline_mode="model", overview_mode="model",
                             concurrency=2, visuals=True, model_policy={})
    figures = [dict(id="fig-a", source_id="s1", page=3, caption=parsed),
               dict(id="fig-r", source_id="s1", page=8, caption="Fig. 8. Efficiency over time")]
    result = asyncio.run(synthesize(question="Which pump?", language="en", cards=deepcopy(PUMP_CARDS), sources=PUMP_SOURCES,
                                    max_sections=2, call=Picker(), checkpoint=MemoryCheckpoint(), check=lambda: None,
                                    policy=policy, figures=figures))
    assert result.coverage["figure_captions"] == {"fig-a": "Fig. 3. System model of the pump loop."}
