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
    with pytest.raises(SynthesisContractError, match="Incomplete"):
        run(model)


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
    settings = Settings(data_dir=tmp_path)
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
    assert "not a generic academic template" in INSTRUCTIONS["report_outline"]
    assert "Plain prose/cells only" in INSTRUCTIONS["report_section"]
