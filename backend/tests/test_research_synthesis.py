"""Adversarial, offline tests of report synthesis, not report quality scores."""
import asyncio
from copy import deepcopy

import pytest

from app.agents.research_synthesis import (
    INSTRUCTIONS, SynthesisContractError, draft_items, inventory, reviewed_ids, synthesize,
)
from app.core.config import Settings
from app.db.sqlite import init_db
from app.services.research import start_research
from app.services.research_report_state import ReportCheckpoint


CARDS = [
    dict(id="a", source_id="s1", quote="Pump A used 42 watts in cold weather.", claim="Pump A used 42 watts.",
         origin="native_table", locator="Table 3", confidence="high"),
    dict(id="b", source_id="s2", quote="Pump B used 42 watts in warm weather.", claim="Pump B used 42 watts.",
         origin="native_page", locator="p. 6", confidence="high"),
]
SOURCES = {"s1": dict(title="Pump manual", url="https://example.org/manual", content_status="fulltext"),
           "s2": dict(title="Field report", url="https://example.org/report", content_status="abstract_only")}


class MemoryCheckpoint:
    def __init__(self):
        self.rows = {}

    def get(self, key):
        return self.rows.get(key)

    def lookup(self, key):
        return key in self.rows, self.rows.get(key)

    def put(self, key, value):
        self.rows[key] = deepcopy(value)


class Model:
    def __init__(self):
        self.calls = []
        self.swap_owner = False
        self.missing_verdict = False
        self.unknown_card = False

    async def __call__(self, role, data, schema):
        self.calls.append((role, data))
        if role == "report_outline":
            return dict(sections=[dict(title="Weather-dependent power use", card_ids=["a", "b"])])
        if role == "report_section":
            return dict(blocks=[dict(text="Pump A used 42 watts in warm weather." if self.swap_owner else
                                         "Pump A used 42 watts in cold weather.", kind="finding",
                                     card_ids=["unknown"] if self.unknown_card else ["a"])],
                        tables=[dict(columns=["Pump", "Condition", "Power"], rows=[dict(
                            cells=["B", "warm weather", "42 watts"], card_ids=["b"])])])
        if role == "report_overview":
            return dict(blocks=[dict(text="The conditions differ, so these measurements do not establish a ranking.",
                                     kind="inference", card_ids=["a", "b"])], tables=[])
        if role == "report_verify":
            items = [] if self.missing_verdict else data["items"]
            return dict(verdicts=[dict(id=x["id"], supported="Pump A used 42 watts in warm" not in x["text"],
                                      reason="Condition mismatch" if "Pump A used 42 watts in warm" in x["text"] else
                                             "Supported by the supplied quote and context") for x in items])
        raise AssertionError(role)


def run(model=None, cache=None, cards=None, check=lambda: None):
    return asyncio.run(synthesize(question="Which pump should I choose for cold weather?", language="en",
        cards=CARDS if cards is None else cards, sources=SOURCES, max_sections=2,
        call=model or Model(), checkpoint=cache or MemoryCheckpoint(), check=check))


def test_question_led_sections_tables_and_reviewed_overview():
    model = Model()
    result = run(model)
    assert result.status == "verified"
    assert result.sections[0]["title"] == "Weather-dependent power use"
    assert result.sections[0]["tables"][0]["rows"][0]["cells"] == ["B", "warm weather", "42 watts"]
    assert result.overview[0]["kind"] == "inference"
    assert [x[0] for x in model.calls] == ["report_outline", "report_section", "report_verify", "report_overview", "report_verify"]
    assert "cold weather" in model.calls[0][1]["question"]
    assert model.calls[2][1]["evidence"][1]["source"]["content_status"] == "abstract_only"


def test_global_number_match_is_not_semantic_support():
    model = Model()
    model.swap_owner = True
    result = run(model)
    assert result.status == "partial"
    assert not result.sections[0]["blocks"]
    assert result.sections[0]["tables"]  # the correct control survives
    assert result.rejected[0]["reason"] == "Condition mismatch"


@pytest.mark.parametrize("text", ["Pump A used 99 watts.", "Read https://evil.example", "Fact [W999]", "<b>Fact</b>",
                                  "![figure](evil)", "### False report heading"])
def test_unsupported_numbers_and_model_citations_are_rejected(text):
    items, tables, rejected = draft_items(dict(blocks=[dict(text=text, kind="finding", card_ids=["a"])], tables=[]),
                                         inventory(CARDS))
    assert not items and not tables and rejected


def test_unknown_card_and_incomplete_review_fail_closed():
    model = Model()
    model.unknown_card = True
    result = run(model)
    assert result.status == "partial" and not result.sections[0]["blocks"]
    model = Model()
    model.missing_verdict = True
    result = run(model)
    assert result.status == "partial" and not result.sections[0]["blocks"] and result.rejected


@pytest.mark.parametrize("verdicts", [
    [dict(id="p0", supported="true", reason="yes")],
    [dict(id="unknown", supported=True, reason="yes")],
    [dict(id="p0", supported=True)],
    [dict(id=["p0"], supported=True, reason="yes")],
])
def test_support_review_schema_is_strict(verdicts):
    with pytest.raises(SynthesisContractError):
        reviewed_ids(dict(verdicts=verdicts), [dict(id="p0")])


def test_generated_only_measurements_rejected_even_if_native_number_elsewhere():
    cards = inventory(deepcopy(CARDS))
    cards["a"]["provenance"] = [dict(origin="vision", page=3, asset_id="asset")]
    items, _, rejected = draft_items(dict(blocks=[dict(text="Pump A used 42 watts.", kind="finding", card_ids=["a", "b"])]), cards)
    assert not items and rejected[0]["reason"] == "Generated visual measurement"


def test_dedup_does_not_merge_independent_sources():
    cards = deepcopy(CARDS)
    cards.append({**cards[0], "id": "duplicate"})
    cards.append({**cards[0], "id": "independent", "source_id": "s2"})
    assert set(inventory(cards)) == {"a", "b", "independent"}


def test_identical_words_with_distinct_contexts_or_origins_are_not_deduplicated():
    cards = deepcopy(CARDS)
    cards.append({**cards[0], "id": "different-condition", "locator": "Warm weather test"})
    cards.append({**cards[0], "id": "generated", "provenance": [dict(origin="vision")]})
    cards.append({**cards[0], "id": "exact-duplicate", "subq_ids": ["other-question"]})
    result = inventory(cards)
    assert set(result) == {"a", "b", "different-condition", "generated"}
    assert result["a"]["duplicate_card_ids"] == ["exact-duplicate"]
    assert result["a"]["subq_ids"] == ["other-question"]


def test_post_review_dedup_preserves_case_sensitive_units_and_context():
    cards = [dict(id="a", source_id="s1", quote="Output: 42 MW.", claim="Output: 42 MW.", locator="Turbine"),
             dict(id="b", source_id="s2", quote="Output: 42 mW.", claim="Output: 42 mW.", locator="Sensor")]
    model = Model()
    async def measurements(role, data, schema):
        if role == "report_section":
            return dict(blocks=[dict(text=c["quote"], kind="finding", card_ids=[c["id"]]) for c in cards], tables=[])
        return await model(role, data, schema)
    result = asyncio.run(synthesize(question="Compare power measurements", language="en", cards=cards, sources=SOURCES,
        max_sections=2, call=measurements, checkpoint=MemoryCheckpoint(), check=lambda: None))
    assert [b["text"] for b in result.sections[0]["blocks"]] == ["Output: 42 MW.", "Output: 42 mW."]


def test_identical_prose_in_distinct_section_contexts_survives():
    model = Model()
    async def contexts(role, data, schema):
        if role == "report_outline":
            return dict(sections=[dict(title="Cold weather", card_ids=["a"]), dict(title="Warm weather", card_ids=["b"])])
        if role == "report_section":
            return dict(blocks=[dict(text="Power: 42 watts.", kind="finding", card_ids=data["section"]["card_ids"])], tables=[])
        return await model(role, data, schema)
    result = asyncio.run(synthesize(question="Compare conditions", language="en", cards=CARDS, sources=SOURCES,
        max_sections=2, call=contexts, checkpoint=MemoryCheckpoint(), check=lambda: None))
    assert len(result.sections) == 2 and all(section["blocks"] for section in result.sections)


@pytest.mark.parametrize("kind", [[], {}, None])
def test_malformed_claim_kind_is_a_rejected_item(kind):
    items, _, rejected = draft_items(dict(blocks=[dict(text="A fact", kind=kind, card_ids=["a"])]), inventory(CARDS))
    assert not items and rejected[0]["reason"] == "Invalid claim kind"


def test_resume_reuses_every_completed_call_and_evidence_change_invalidates():
    model, cache = Model(), MemoryCheckpoint()
    first = run(model, cache)
    calls = len(model.calls)
    assert run(model, cache) == first and len(model.calls) == calls
    cards = deepcopy(CARDS)
    cards[0]["locator"] = "corrected page"
    run(model, cache, cards)
    assert len(model.calls) > calls


def test_cancellation_prevents_checkpoint_after_model_return():
    cache = MemoryCheckpoint()
    checks = 0

    def cancelled():
        nonlocal checks
        checks += 1
        if checks > 1:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        run(cache=cache, check=cancelled)
    assert not cache.rows


def test_no_cards_is_explicit_partial_without_model_call():
    model = Model()
    assert run(model, cards=[]).status == "partial" and not model.calls


def test_outline_assignment_cannot_hide_unmentioned_contradictory_evidence():
    cards = deepcopy(CARDS)
    cards[1]["stance"] = "contradicts"
    model = Model()
    original = model.__call__
    async def ignore_conflict(role, data, schema):
        value = await original(role, data, schema)
        if role == "report_section":
            value["tables"] = []
        if role == "report_overview":
            value["blocks"][0]["card_ids"] = ["a"]
        return value
    result = asyncio.run(synthesize(question="Which pump?", language="en", cards=cards, sources=SOURCES,
        max_sections=2, call=ignore_conflict, checkpoint=MemoryCheckpoint(), check=lambda: None))
    assert result.status == "partial"
    assert result.rejected[-1]["reason"] == "contradictory_evidence_not_discussed"


def test_checkpoint_survives_restart_and_binds_policy(tmp_path):
    settings = Settings(data_dir=tmp_path, assistant_workspace=tmp_path / "workspace")
    init_db(settings.sqlite_db_path)
    tid = start_research(question="Which pump?", settings=settings)
    first = ReportCheckpoint(settings.sqlite_db_path, tid, "model-and-policy-A")
    first.put("outline", dict(sections=[]))
    resumed = ReportCheckpoint(settings.sqlite_db_path, tid, "model-and-policy-A")
    assert resumed.get("outline") == dict(sections=[])
    assert ReportCheckpoint(settings.sqlite_db_path, tid, "model-and-policy-B").get("outline") is None
    first.put("outline", dict(changed=True))
    assert first.get("outline") == dict(sections=[])


def test_prompts_require_conditions_and_do_not_impose_academic_template():
    assert "dataset/split" in INSTRUCTIONS["report_verify"] and "OWNER" in INSTRUCTIONS["report_verify"]
    assert "never generic labels" in INSTRUCTIONS["report_outline"]
    assert "formulas explicitly stated by cited sources" in INSTRUCTIONS["report_section"]
    # The voice of a briefing, not a findings list: no visible kind labels, no talk about the evidence plumbing.
    for role in ("report_section", "report_overview"):
        assert "Never begin a block with a label" in INSTRUCTIONS[role] and "'cards'" in INSTRUCTIONS[role]


def extraction_result(model=None, cards=None):
    from app.services.research_report_budget import ReportAllowance
    return asyncio.run(synthesize(question="Compare conditions", language="en", cards=cards or CARDS, sources=SOURCES,
        max_sections=2, call=model or Model(), checkpoint=MemoryCheckpoint(), check=lambda: None,
        policy=ReportAllowance(2, 0, "model", "extract", 5, 300)))


def heading_model():
    model = Model()
    async def contexts(role, data, schema):
        if role == "report_outline":
            return dict(sections=[dict(title="Pump A in cold weather", card_ids=["a"]),
                                  dict(title="Pump B in warm weather", card_ids=["b"])])
        if role == "report_section":
            return dict(blocks=[dict(text="Consumption was 42 watts.", kind="finding", card_ids=data["section"]["card_ids"])], tables=[])
        if role == "report_overview":
            raise AssertionError("Extraction must not rewrite facts")
        return await model(role, data, schema)
    return contexts


def render_extraction(result):
    from app.agents.research_report_render import render
    return render(run=dict(question="Compare conditions", language="en", stop_reason="covered"), result=result,
        cards=CARDS, sources=[dict(id=s, label=f"W{i}", **value) for i, (s, value) in enumerate(SOURCES.items(), 1)])[0]


def test_extracted_overview_preserves_heading_owner_and_condition():
    result = extraction_result(heading_model())
    report = render_extraction(result)
    summary = report.split("## Coverage and verification limits")[0]
    assert "### Pump A in cold weather\n" in summary and "### Pump B in warm weather\n" in summary
    assert len(result.overview) == 2 and all(b["text"] == "Consumption was 42 watts." for b in result.overview)


def test_extracts_with_identical_prose_keep_distinct_contexts():
    result = extraction_result(heading_model())
    assert result.overview[0]["context_fingerprint"] != result.overview[1]["context_fingerprint"]
    assert render_extraction(result).count("Consumption was 42 watts.") == 4


@pytest.mark.parametrize("alteration", ["missing", "changed", "text", "fingerprint"])
def test_extraction_omits_missing_or_changed_review_context(alteration):
    result = extraction_result(heading_model())
    if alteration == "missing":
        result.overview[0].pop("section_title")
    elif alteration == "changed":
        result.overview[0]["section_title"] = "Different owner"
    elif alteration == "text":
        result.overview[0]["text"] = "An unreviewed paragraph."
    else:
        result.overview[0]["context_fingerprint"] = "invalid"
    summary = render_extraction(result).split("## Pump A in cold weather")[0]
    assert "### Pump A" not in summary and summary.count("Consumption was 42 watts.") == 1
    assert "unreviewed paragraph" not in summary and "Different owner" not in summary


def test_extraction_does_not_detach_table_rows():
    model = Model()
    async def tables_only(role, data, schema):
        result = await model(role, data, schema)
        if role == "report_section":
            result["blocks"] = []
        return result
    result = extraction_result(tables_only)
    assert not result.overview and result.sections[0]["tables"]
    assert any(r["reason"] == "no_eligible_contextual_paragraph" for r in result.rejected)


def test_section_selection_is_bounded_diverse_and_assigned():
    from app.agents.research_synthesis import select_evidence
    cards = {f"c{i}": dict(id=f"c{i}", source_id=f"s{i % 4}", locator=f"condition {i}", quote="Direct complete quote.",
                           claim="A direct observation", confidence="high", stance="contradicts" if i == 40 else "supports")
             for i in range(50)}
    cards["oversize"] = dict(id="oversize", source_id="s1", quote="X" * 70000)
    selected, excluded = select_evidence(list(cards), cards, cards)
    assert len(selected) == 24 and "c40" in selected and len({cards[c]["source_id"] for c in selected}) == 4
    assert dict(card_id="oversize", reason="oversized_evidence_appendix_only") in excluded
    assert (selected, excluded) == select_evidence(list(reversed(cards)), cards, cards)
    assert all(cards[c]["quote"] == "Direct complete quote." for c in selected)


def test_overview_uses_only_accepted_text_and_cited_cards():
    model = Model()
    async def selective(role, data, schema):
        if role == "report_outline":
            return dict(sections=[dict(title="Power", card_ids=["a", "b"])])
        if role == "report_section":
            return dict(blocks=[dict(text="Pump A used 42 watts in cold weather.", kind="finding", card_ids=["a"]),
                                dict(text="Rejected claim.", kind="finding", card_ids=["b"])], tables=[])
        if role == "report_verify":
            return dict(verdicts=[dict(id=x["id"], supported=x["text"] != "Rejected claim.", reason="Checked") for x in data["items"]])
        assert role == "report_overview"
        assert [c["id"] for c in data["evidence"]] == ["a"]
        assert "Rejected claim" not in str(data["sections"])
        return dict(blocks=[dict(text="A condition-specific measurement.", kind="inference", card_ids=["a"])], tables=[])
    result = run(selective)
    assert result.sections[0]["blocks"] and result.status == "partial"


def test_concurrent_sections_preserve_order_and_join_on_stop():
    async def main():
        active, peak, stopped = 0, 0, []
        async def model(role, data, schema):
            nonlocal active, peak
            if role == "report_outline":
                return dict(sections=[dict(title=title, card_ids=[identity]) for title, identity in [("First", "a"), ("Second", "b")]])
            if role == "report_section":
                active += 1
                peak = max(peak, active)
                try:
                    if data["section"]["title"] == "Second":
                        await asyncio.sleep(0.01)
                        raise asyncio.CancelledError
                    await asyncio.Event().wait()
                finally:
                    active -= 1
                    stopped.append(data["section"]["title"])
            raise AssertionError(role)
        with pytest.raises(asyncio.CancelledError):
            await synthesize(question="Compare", language="en", cards=CARDS, sources=SOURCES, max_sections=2,
                call=model, checkpoint=MemoryCheckpoint(), check=lambda: None)
        assert peak == 2 and active == 0 and set(stopped) == {"First", "Second"}
    asyncio.run(main())


def test_primary_sections_precede_optional_comparisons():
    from app.services.research_report_budget import ReportAllowance
    order = []
    async def model(role, data, schema):
        if role == "report_outline":
            return dict(sections=[dict(title="Optional comparison", card_ids=["a", "b"]),
                dict(title="First question", subq_id="q1", card_ids=["a"]),
                dict(title="Second question", subq_id="q2", card_ids=["b"])])
        if role == "report_section":
            title = data["section"]["title"]
            if title == "First question":
                await asyncio.sleep(0.01)
            order.append(title)
            return dict(blocks=[dict(text="A supported observation.", kind="finding", card_ids=data["section"]["card_ids"])], tables=[])
        if role == "report_verify":
            order.append("review:" + data["items"][0]["section_title"])
            return dict(verdicts=[dict(id=x["id"], supported=True, reason="Supported") for x in data["items"]])
        raise AssertionError(role)
    cards = [{**CARDS[0], "subq_ids": ["q1"]}, {**CARDS[1], "subq_ids": ["q2"]}]
    result = asyncio.run(synthesize(question="Compare", language="en", cards=cards, sources=SOURCES, max_sections=3,
        subquestions=[dict(id="q1", text="First question"), dict(id="q2", text="Second question")],
        policy=ReportAllowance(2, 1, "model", "extract", 7, 330), call=model,
        checkpoint=MemoryCheckpoint(), check=lambda: None))
    assert [s["title"] for s in result.sections] == ["First question", "Second question", "Optional comparison"]
    assert order.index("Optional comparison") > order.index("review:First question")
    assert order.index("Optional comparison") > order.index("review:Second question")


@pytest.mark.parametrize("formula", [r"$a < b$ and $c > d$", r"$a<b$ and $c>d$", r"$$a < b$$ and $$c > d$$",
                                      r"$a<b \land c>d$", r"$$a<b\land c>d$$", r"$a<b<c$", r"$$a<b<=c>d$$",
                                      r"$a<b+c>d$", r"$a<b\leq c>d$",
                                      r"$a<b-c>d$", r"$$a<b-c>d$$", r"$a<b>c$", r"$$a<b>c$$",
                                      r"$a <b > c$", r"$$x<lower-upper>y$$", r"$a<b>c<d>e$",
                                      r"$x_1 = \frac{a}{b}$", "$$x_1 =\n a + b$$"])
@pytest.mark.parametrize("overview_mode", ["model", "extract"])
def test_math_survives_section_overview_and_table_pipeline(formula, overview_mode):
    from types import SimpleNamespace
    cards = [dict(id="a", source_id="s1", quote=formula, claim=formula)]
    reviewed = []
    async def model(role, data, schema):
        if role == "report_outline":
            return dict(sections=[dict(title="Formula relations", card_ids=["a"])])
        if role in {"report_section", "report_overview"}:
            return dict(blocks=[dict(text=formula, kind="finding", card_ids=["a"])],
                tables=[dict(columns=["Relation", "Context"], rows=[dict(cells=[formula, "Source relation"], card_ids=["a"])])]
                    if role == "report_section" else [])
        reviewed.extend(data["items"])
        return dict(verdicts=[dict(id=item["id"], supported=True, reason="Source states the formula") for item in data["items"]])
    policy = SimpleNamespace(primary_capacity=1, comparison_capacity=0, outline_mode="model",
                             overview_mode=overview_mode, concurrency=1, model_policy={})
    result = asyncio.run(synthesize(question="Explain the relations", language="en", cards=cards, sources=SOURCES,
        max_sections=1, call=model, checkpoint=MemoryCheckpoint(), check=lambda: None, policy=policy))
    assert result.status == "verified"
    assert result.sections[0]["blocks"][0]["text"] == formula
    assert result.sections[0]["tables"][0]["rows"][0]["cells"][0] == formula
    assert result.overview[0]["text"] == formula
    assert all(formula in item["text"] for item in reviewed)


@pytest.mark.parametrize("text", ["$a < b$ https://evil.example", "$[W1]$", "$<b>unsafe</b>$",
    "$![x](evil)$", "$a$\n# injected", "$a$\n```inject", "$x=99$", "$<b>$ and $</b>$", "<img $a$ src=x>", "<b $a$>text</b>",
    '$<input disabled>$', '$<img src=x>$', '$<b title="x">text</b>$', '$<!-- comment -->$',
    '$a<b>c</b>d$', '$a<b title="x">c$', '$a<b disabled>c$', '$a<b/>c$', '$a</b>c$',
    '$a<b>$', '$<b>c$', '$a<b>c$ <b>text</b>', '<b $a<b>c$>text</b>',
    r'$a<b>c \input{x}$ <b>text</b>', '$a<b>c$ [W1]', '$a<b>c$ https://evil.example',
    '$a<b>c$\n# control', '$a<b-c>d$ $x=99$',
    r'$a<b \land c>d$ <img src=x>', '$a<b \\land c>d$\n# control', r'$a<b \land c>d$ [W1]'])
def test_math_does_not_bypass_prose_or_evidence_checks(text):
    from app.agents.research_synthesis import validate_item
    with pytest.raises(SynthesisContractError):
        validate_item(dict(text=text, kind="finding", card_ids=["a"]), inventory(CARDS))


def test_math_never_bypasses_identity_or_support_review():
    from app.agents.research_synthesis import validate_item
    with pytest.raises(SynthesisContractError):
        validate_item(dict(text="$a < b$", kind="finding", card_ids=["missing"]), inventory(CARDS))
    async def model(role, data, schema):
        if role == "report_section":
            return dict(blocks=[dict(text="$a < b$", kind="finding", card_ids=["a"])])
        if role == "report_verify":
            return dict(verdicts=[dict(id=item["id"], supported=False, reason="Formula not stated") for item in data["items"]])
        return await Model()(role, data, schema)
    result = run(model)
    assert not result.sections[0]["blocks"] and any(r["reason"] == "Formula not stated" for r in result.rejected)


def test_math_delimiters_do_not_cross_cell_boundaries():
    draft = dict(blocks=[], tables=[dict(columns=["First", "Second"], rows=[dict(
        cells=["$a < b", "c > d$"], card_ids=["a"])])])
    items, tables, rejected = draft_items(draft, inventory(CARDS))
    # Each unmatched cell is ordinary prose; joined comparison signs would
    # trigger the HTML heuristic if row assembly repeated prose validation.
    assert items and not rejected and tables[0]["rows"][0]["cells"] == ["$a < b", "c > d$"]
    draft["tables"][0]["rows"][0]["cells"] = ["$<b>", "unsafe</b>$"]
    assert draft_items(draft, inventory(CARDS))[2]


def test_independent_cell_checks_preserve_total_review_item_limit():
    draft = dict(blocks=[], tables=[dict(columns=["Column " + chr(65 + i) for i in range(10)],
        rows=[dict(cells=["x" * 1100] * 10, card_ids=["a"])])])
    items, tables, rejected = draft_items(draft, inventory(CARDS))
    assert not items and not tables[0]["rows"]
    assert rejected[0]["reason"] == "Claim exceeds bounded text length"


def test_block_styles_subheadings_and_bullets():
    cards = inventory(CARDS)
    draft = {"blocks": [
        {"style": "subheading", "text": "Why the conditions matter"},
        {"style": "bullets", "items": ["Pump A used 42 watts in cold weather.", "Pump B used 42 watts in warm weather."],
         "kind": "finding", "card_ids": ["a", "b"]},
        {"style": "subheading", "text": "A dangling heading with 12 numbers"},
        {"style": "quote", "text": "Equal watts under different weather are not a tie.", "kind": "inference", "card_ids": ["a", "b"]},
        {"style": "table", "text": "x", "kind": "finding", "card_ids": ["a"]},
        {"style": "bullets", "items": ["only one"], "kind": "finding", "card_ids": ["a"]},
    ], "tables": []}
    items, _, rejected = draft_items(draft, cards)
    assert [(i["id"], i["style"]) for i in items] == [("h0", "subheading"), ("p1", "bullets"), ("p3", "quote")]
    assert items[1]["items"][1].startswith("Pump B") and "Pump A" in items[1]["text"]
    assert {r["id"] for r in rejected} == {"p2", "p4", "p5"}
    # A bullet with a number absent from its quotes rejects the whole bullets block.
    _, _, rejected = draft_items({"blocks": [{"style": "bullets", "items": ["Pump A used 99 watts.", "Pump B too."],
                                              "kind": "finding", "card_ids": ["a"]}]}, cards)
    assert rejected and "Number absent" in rejected[0]["reason"]


def test_long_structured_sections_are_trimmed_not_dropped():
    from app.agents.research_synthesis import MAX_BLOCKS

    cards = inventory(CARDS)
    paragraph = {"text": "Pump A used 42 watts in cold weather.", "kind": "finding", "card_ids": ["a"]}
    blocks = [{"style": "subheading", "text": f"Part {chr(65 + i % 26)}"} if i % 3 == 0 else paragraph
              for i in range(MAX_BLOCKS + 5)]
    items, _, rejected = draft_items({"blocks": blocks[:20], "tables": []}, cards)
    assert len(items) == 20 and not rejected                 # 20 blocks: a normal structured section
    items, _, rejected = draft_items({"blocks": blocks, "tables": [], "diagrams": [{}] * 3}, cards)
    assert len(items) == MAX_BLOCKS and rejected[0]["reason"] == f"trimmed to {MAX_BLOCKS} blocks"


def test_a_cited_sources_year_and_venue_are_grounded_numbers():
    """'Published in Drones in 2025' is a source fact (its quality label), not an invented number."""
    cards = {c: {**card, "source_quality": "peer-reviewed paper · Drones · 2025 · 12 citations"}
             for c, card in inventory(CARDS).items()}
    items, _tables, rejected = draft_items(dict(blocks=[dict(
        text="Pump manual (Drones, 2025, cited 12 times) reports Pump A used 42 watts.", kind="finding",
        card_ids=["a"])], tables=[]), cards)
    assert items and not rejected
    items, _tables, rejected = draft_items(dict(blocks=[dict(text="Pump A used 42 watts in 2019.", kind="finding",
                                                             card_ids=["a"])], tables=[]), cards)
    assert not items and rejected                       # a year the source record lacks is still invented


def test_formula_paragraphs_must_name_their_work():
    assert "names the work it comes from" in INSTRUCTIONS["report_section"]
    assert "symbol for symbol" in INSTRUCTIONS["report_verify"]


def test_vietnamese_keeps_english_terms_of_art_everywhere_aya_writes():
    from app.agents.graph import ANSWER_STYLE
    from app.agents.research_prompts import system_prompt
    from app.agents.style import VIETNAMESE_TERMS

    assert "downstream task" in VIETNAMESE_TERMS
    assert VIETNAMESE_TERMS in INSTRUCTIONS["report_section"] and VIETNAMESE_TERMS in INSTRUCTIONS["report_overview"]
    assert VIETNAMESE_TERMS in ANSWER_STYLE
    assert VIETNAMESE_TERMS in system_prompt("scope", "{}", untrusted_rule="", language="vi")
    assert VIETNAMESE_TERMS not in system_prompt("scope", "{}", untrusted_rule="", language="en")
