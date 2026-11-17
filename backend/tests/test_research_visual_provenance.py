"""Offline extraction-to-report regressions for generated quantitative evidence."""
import asyncio

import httpx
import pytest

from app.agents import research_runner as runner
from app.agents.research_writer import write_report
from test_research_runner import env, start


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("No network in research provenance regressions")
    monkeypatch.setattr(httpx.Client, "send", blocked)
    monkeypatch.setattr(httpx.AsyncClient, "send", blocked)


@pytest.mark.parametrize("statement", [
    "The model reaches ninety percent accuracy, twice the baseline.",
    "Accuracy is ninety percent.",
    "The model is twice as accurate as the baseline.",
    "The method halves the error rate.",
    "The method offers a tenfold speedup.",
    "The method offers a fiftyfold speedup.",
    "The diagram compares hundreds of samples.",
    "The method takes a twentieth of the baseline time.",
    "The output takes a third of the baseline time.",
    "The model reaches một trăm phần trăm accuracy.",
])
@pytest.mark.parametrize("origin", ["vision", "native_page", "native_table", "native_caption"])
def test_quantities_without_digits_require_native_evidence_through_report(env, statement, origin):
    tid = start(env)
    env.store.update(tid, language="en")
    env.store.replace_subquestions(tid, [dict(text="What does the evaluation show?")])
    source = env.store.mark_source(env.store.source(tid, dict(url="https://evidence.example/paper"))["id"],
                                   text="Native context and references unrelated to measurements. " * 8)
    evidence = [dict(origin=origin, source_id=source["id"], page=7, locator="Evaluation",
                     asset_id=None, text=statement)]
    # Unrelated native numbers must never validate a generated measurement.
    if origin == "vision":
        evidence.append(dict(origin="native_page", source_id=source["id"], page=9, locator="References",
                             asset_id=None, text="References: ninety volumes, twice reprinted."))
    env.store.save_spans(source, evidence)
    source = env.store.get_source(source["id"])
    env.client.overrides["extract"] = dict(cards=[dict(claim=statement, quote=statement, numbers=[])])
    async def extract_and_render():
        instance = runner._Runner(tid, env.deps, asyncio.Queue())
        await instance.extract(env.store.subquestions(tid)[0], source, {}, 1)
        return await write_report(tid, env.store, env.deps)
    report = asyncio.run(extract_and_render())
    cards = env.store.cards(tid)
    if origin == "vision":
        assert not cards and statement not in report
        assert env.store.get(tid)["usage"]["cards_rejected"] >= 1
        assert "No usable retained evidence found" in report
        assert "synthesis and support review are incomplete" in report
    else:
        assert len(cards) == 1 and cards[0]["provenance"][0]["origin"] == origin
        assert "“" + statement + "” [W1]" in report


def test_quantitative_claim_cannot_hide_behind_qualitative_visual_quote(env):
    tid = start(env)
    env.store.replace_subquestions(tid, [dict(text="How does the diagram work?")])
    source = env.store.mark_source(env.store.source(tid, dict(url="https://evidence.example/diagram"))["id"],
                                   text="Native background. " * 30)
    quote = "The diagram routes input through a shared encoder."
    env.store.save_spans(source, [dict(origin="vision", source_id=source["id"], page=1,
                                     locator="Diagram", asset_id=None, text=quote)])
    env.client.overrides["extract"] = dict(cards=[dict(claim="The method doubles accuracy.", quote=quote)])
    async def extract():
        instance = runner._Runner(tid, env.deps, asyncio.Queue())
        await instance.extract(env.store.subquestions(tid)[0], env.store.get_source(source["id"]), {}, 1)
    asyncio.run(extract())
    assert env.store.cards(tid) == []

