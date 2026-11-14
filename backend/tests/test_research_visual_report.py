"""Offline generated-description attribution from extraction through cleanup."""
import asyncio

import httpx
import pytest

from app.agents import research_runner as runner
from app.agents.research_writer import write_report
from test_research_runner import env, start


@pytest.mark.parametrize("language,label", [
    ("en", "Visual inference (model-generated description)"),
    ("vi", "Suy luận từ hình ảnh (mô tả do mô hình tạo)"),
])
@pytest.mark.parametrize("paraphrase", [False, True])
def test_generated_provenance_survives_rendering_and_cleanup(env, monkeypatch, language, label, paraphrase):
    def blocked(*args, **kwargs):
        pytest.fail("No network in report provenance regressions")
    monkeypatch.setattr(httpx.Client, "send", blocked)
    monkeypatch.setattr(httpx.AsyncClient, "send", blocked)
    tid = start(env)
    env.store.update(tid, language=language)
    env.store.replace_subquestions(tid, [dict(text="Describe the architecture")])
    source = env.store.mark_source(env.store.source(tid, dict(url="https://evidence.example/paper"))["id"],
                                   text="Native architecture context. " * 20)
    quote = "The diagram routes input through a shared encoder."
    claim = "The architecture uses a shared encoder." if paraphrase else quote
    env.store.save_spans(source, [dict(origin="vision", source_id=source["id"], page=4,
                                     locator="Architecture diagram", asset_id=None, text=quote)])
    env.client.overrides["extract"] = dict(cards=[dict(claim=claim, quote=quote, numbers=[])])
    async def extract_and_render():
        instance = runner._Runner(tid, env.deps, asyncio.Queue())
        await instance.extract(env.store.subquestions(tid)[0], env.store.get_source(source["id"]), {}, 1)
        return await write_report(tid, env.store, env.deps)
    report = asyncio.run(extract_and_render())
    card, = env.store.cards(tid)
    assert card["provenance"][0]["origin"] == "vision"
    assert f"{label}: {claim} [W1]" in report
    assert "“" + quote + "”" not in report
    assert "accessed" in report if language == "en" else "truy cập" in report
    env.tasks.save_report(tid, dict(text=report, sources=[]), "done")
    env.store.sweep_terminal()
    assert env.store.get(tid)["cleanup_completed"] == 1
    assert env.store.cards(tid)[0]["provenance"][0]["origin"] == "vision"
    assert asyncio.run(write_report(tid, env.store, env.deps)) == report
