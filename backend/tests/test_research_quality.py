import asyncio
import json
from types import SimpleNamespace

from app.agents import research_runner as runner
from app.services.research_quality import quality_label, quality_summary, source_quality
from test_research_runner import QUESTIONS, collect, env, start  # noqa: F401 (fixture)


def tier(**source):
    return source_quality(source)["tier"]


def test_tiers_from_metadata_and_url():
    assert tier(url="https://ieeexplore.ieee.org/document/1", kind="paper") == "peer_reviewed"
    assert tier(url="https://x.org/a.pdf", kind="paper", meta={"venue": "IEEE Trans. Vehicular Technology"}) == "peer_reviewed"
    assert tier(url="https://arxiv.org/abs/2401.1", kind="paper") == "preprint"
    assert tier(url="https://x.org/a.pdf", kind="paper", meta={"venue": "arXiv (Cornell University)"}) == "preprint"
    assert tier(url="https://www.3gpp.org/spec", kind="web") == "official"
    assert tier(url="https://cs.stanford.edu/notes", kind="web") == "official"
    assert tier(url="https://someblog.dev/post", kind="web") == "web"
    assert tier(url="library:doc", kind="library") == "library"
    assert tier(url="https://x.org", kind="web", title="Client Challenge") == "low"
    assert tier(url="https://x.org", kind="web", status="read", chars=120) == "low"
    assert tier(url="https://x.org", kind="paper", meta={"venue": "Nature", "retracted": True}) == "low"


def test_labels_and_summary():
    quality = source_quality(dict(url="https://x.org/a.pdf", kind="paper", meta={
        "venue": "IEEE Transactions on Vehicular Technology", "year": 2026, "citations": 12}))
    assert quality_label(quality, "vi") == "bài báo có bình duyệt · IEEE Transactions on Vehicular Technology · 2026 · 12 trích dẫn"
    assert quality_label(quality, "en").startswith("peer-reviewed paper")
    sources = [dict(url="https://arxiv.org/abs/1", kind="paper"), dict(url="https://ieeexplore.ieee.org/d/1", kind="paper"),
               dict(url="https://arxiv.org/abs/2", kind="paper")]
    assert quality_summary(sources, "vi") == "1 bài báo có bình duyệt, 2 preprint (chưa bình duyệt)"


ABSTRACT = ("We propose a semantic communication scheme for UAV swarms. Output was measured at 42 percent higher task "
            "accuracy than the bit-level baseline in our simulations, while the energy per frame stayed within the "
            "budget of the onboard computer. The method combines reinforcement learning with a learned codec.")


def test_abstracts_become_cited_abstract_only_sources(env, monkeypatch):
    async def papers(query, *args):
        env.calls["papers"].append(query)
        return [SimpleNamespace(pdf_url="", url=f"https://doi.org/10.1/{i}-{abs(hash(query)) % 997}", title=f"Paper {i}",
                                abstract=ABSTRACT if i < 3 else "too short", year=2025, venue="IEEE TWC",
                                citation_count=7, doi="", authors=["A"], providers=["openalex"]) for i in range(4)]

    def triage(data):
        papers_with = [c["id"] for c in data["candidates"] if c["has_abstract"]]
        assert all("quality" in c for c in data["candidates"])
        return dict(source_ids=[c["id"] for c in data["candidates"] if not c["has_abstract"]][:2],
                    abstract_ids=papers_with + ["not-a-candidate"])

    seen = {}

    def abstracts(data):
        ids = [line.split(": ")[1].rstrip("]") for line in data.splitlines() if line.startswith("[source_id: ")]
        seen.setdefault("batches", []).append(ids)
        return dict(cards=[dict(source_id=ids[0], claim="Task accuracy rose", quote="Output was measured at 42 percent "
                                "higher task accuracy than the bit-level baseline", numbers=[], locator="Abstract",
                                stance="supports", confidence="high"),
                           dict(source_id=ids[1], claim="Invented", quote="This sentence is not in the abstract at all.",
                                numbers=[], locator="Abstract", stance="neutral", confidence="medium"),
                           dict(source_id="elsewhere", claim="x", quote="Output was measured at 42 percent", numbers=[],
                                locator="Abstract", stance="neutral", confidence="low")])

    env.client.overrides["plan"] = dict(objective="Goal", subquestions=[
        {**q, "source_hints": ["academic"]} for q in QUESTIONS])
    env.client.overrides["triage"] = triage
    env.client.overrides["extract_abstracts"] = abstracts
    monkeypatch.setattr(runner, "find_papers", papers)
    tid = start(env, auto_approve=True)
    asyncio.run(collect(env, tid))
    assert seen["batches"] and all(len(batch) <= runner.ABSTRACT_BATCH for batch in seen["batches"])
    sources = env.store.sources(tid)
    cited = [s for s in sources if s["acquisition"] == "scholarly_metadata"]
    assert cited and all(s["status"] == "read" and s["label"] and s["content_status"] == "abstract_only" for s in cited)
    assert all(s["meta"]["venue"] == "IEEE TWC" for s in cited)
    cards = [c for c in env.store.cards(tid) if c["source_id"] in {s["id"] for s in cited}]
    assert cards and all(c["locator"] == "Abstract" and c["confidence"] == "medium" for c in cards)
    # The paper whose only card quoted text that is not in its abstract stays uncited.
    uncited = [s for s in sources if s["kind"] == "paper" and s["status"] == "found"
               and len((s.get("meta") or {}).get("abstract") or "") >= runner.ABSTRACT_MIN]
    assert uncited
    assert json.dumps(cards[0]["provenance"]) == "[]"
