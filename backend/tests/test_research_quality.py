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


def test_an_arxiv_paper_published_at_a_venue_counts_as_peer_reviewed(monkeypatch):
    """Run 67a458ea: GMAN (AAAI), TimeXer (NeurIPS) and STAEformer (CIKM) came from the arXiv search,
    which has no venue, and were all labelled preprints."""
    import asyncio
    from types import SimpleNamespace

    from app.agents import research_runner

    stored = {
        "a": dict(id="a", url="http://arxiv.org/abs/1911.08415v2", title="GMAN", kind="paper", meta=dict(venue="", year=2019)),
        "b": dict(id="b", url="https://arxiv.org/pdf/2404.12460", title="Map matching", kind="paper", meta=dict(venue="")),
        "c": dict(id="c", url="https://example.org/blog", title="Blog", kind="web", meta={}),
    }

    class Store:
        def merge_meta(self, source_id, updates):
            stored[source_id]["meta"] = {**stored[source_id]["meta"], **updates}

        def get_source(self, source_id):
            return stored[source_id]

    asked = []

    async def venues(ids, settings=None):
        asked.append(sorted(ids))
        return {"1911.08415": dict(venue="Proceedings of the AAAI Conference on Artificial Intelligence", year=2020,
                                   citations=2550, doi="10.1609/aaai.v34i01.5477"),
                "2404.12460": dict(venue="", year=2024, citations=9, doi="")}
    monkeypatch.setattr(research_runner, "published_venues", venues)
    runner = SimpleNamespace(store=Store(), settings=None)
    result = asyncio.run(research_runner._Runner.enrich_venues(runner, dict(stored)))
    assert asked == [["1911.08415", "2404.12460"]]                 # only arXiv papers without a venue
    assert source_quality(result["a"])["tier"] == "peer_reviewed"
    assert source_quality(result["b"])["tier"] == "preprint" and result["b"]["meta"]["citations"] == 9
    asyncio.run(research_runner._Runner.enrich_venues(runner, dict(stored)))
    assert len(asked) == 1                                          # looked up once per paper

    async def down(ids, settings=None):
        raise TimeoutError
    monkeypatch.setattr(research_runner, "published_venues", down)
    fresh = {"d": dict(id="d", url="https://arxiv.org/abs/2001.02908", title="STTN", kind="paper", meta={})}
    stored.update(fresh)
    assert asyncio.run(research_runner._Runner.enrich_venues(runner, dict(fresh)))["d"]["meta"] == {}   # best effort


def test_openalex_maps_published_versions_back_to_their_arxiv_ids(monkeypatch):
    from app.tools import research_sources

    class Response:
        def json(self):
            return {"results": [
                {"doi": "https://doi.org/10.1609/aaai.v34i01.5477", "publication_year": 2020, "cited_by_count": 2550,
                 "locations": [{"source": {"display_name": "Proceedings of the AAAI Conference on Artificial Intelligence",
                                           "type": "conference"}, "version": "publishedVersion", "landing_page_url": "https://ojs.aaai.org/x"},
                               {"source": {"display_name": "arXiv", "type": "repository"}, "version": "submittedVersion",
                                "landing_page_url": "https://arxiv.org/abs/1911.08415"}]},
                {"doi": "https://doi.org/10.48550/arxiv.2404.12460", "publication_year": 2024, "cited_by_count": 9,
                 "locations": [{"source": {"display_name": "arXiv", "type": "repository"}, "version": "submittedVersion"}]}]}

    seen = []

    async def get(client, url, **kwargs):
        seen.append(kwargs["params"]["filter"])
        return Response()
    monkeypatch.setattr(research_sources, "_get", get)
    found = asyncio.run(research_sources.published_venues(["1911.08415", "2404.12460", "not-an-id"]))
    assert seen == ["doi:10.48550/arxiv.1911.08415|10.48550/arxiv.2404.12460"]
    assert found["1911.08415"]["venue"].startswith("Proceedings of the AAAI") and found["1911.08415"]["doi"] == "10.1609/aaai.v34i01.5477"
    assert found["2404.12460"] == dict(venue="", year=2024, citations=9, doi="")
    assert research_sources.arxiv_id("https://ar5iv.labs.arxiv.org/html/1905.10709") == "1905.10709"


def test_a_paper_pdf_found_by_web_search_on_a_publisher_host_is_peer_reviewed():
    for url in ("https://www.vldb.org/pvldb/vol15/p2733-shao.pdf",
                "https://www.sciopen.com/local/article_pdf/10.26599/BDMA.2025.9020069.pdf"):
        assert source_quality(dict(url=url, kind="web", status="read", chars=50000))["tier"] == "peer_reviewed"
    assert source_quality(dict(url="https://www.bmc.com/blogs/x", kind="web"))["tier"] == "web"


def test_web_found_papers_get_their_venue_by_doi_or_exact_title(monkeypatch):
    from app.tools import research_sources as rs

    assert rs.doi_in_url("https://x.org/local/article_pdf/10.26599/BDMA.2025.9020069.pdf") == "10.26599/bdma.2025.9020069"
    assert rs.doi_in_url("https://example.org/blog/post") == ""
    assert rs._title_matches("Decoupled Dynamic Spatial-Temporal Graph Neural Network for ...",
                             "Decoupled dynamic spatial-temporal graph neural network for traffic forecasting")
    assert not rs._title_matches("Graph neural networks for traffic", "Graph neural networks for traffic forecasting: a survey")
    assert not rs._title_matches("Short title", "Short title")                     # too short to identify a paper

    icde = {"display_name": "Reducing uncertainty of low-sampling-rate trajectories", "doi": "https://doi.org/10.1109/icde.2012.42",
            "publication_year": 2012, "cited_by_count": 300,
            "primary_location": {"source": {"display_name": "2012 IEEE 28th International Conference on Data Engineering",
                                            "type": "conference"}, "version": "publishedVersion"}}
    other = {"display_name": "Reducing uncertainty of trajectories in another setting", "doi": "https://doi.org/10.1/x",
             "primary_location": {"source": {"display_name": "Some Journal", "type": "journal"}}}
    bdma = {"display_name": "Taxi flow", "doi": "https://doi.org/10.26599/bdma.2025.9020069", "publication_year": 2025,
            "primary_location": {"source": {"display_name": "Big Data Mining and Analytics", "type": "journal"}}}
    preprint = {"display_name": "A preprint on taxi demand forecasting with graphs", "doi": "https://doi.org/10.48550/arxiv.2501.1",
                "locations": [{"source": {"display_name": "arXiv (Cornell University)", "type": "repository"}}]}
    seen = []

    async def get(client, url, **kwargs):
        params = kwargs["params"]
        seen.append(params.get("filter") or params.get("search"))
        results = [bdma] if "filter" in params else [other, icde, preprint]
        return SimpleNamespace(json=lambda: {"results": results})
    monkeypatch.setattr(rs, "_get", get)
    found = asyncio.run(rs.venues_by_identity({
        "doi": dict(doi="10.26599/bdma.2025.9020069", title="www.sciopen.com"),
        "title": dict(title="Reducing Uncertainty of Low-Sampling-Rate Trajectories"),
        "pre": dict(title="A preprint on taxi demand forecasting with graphs"),
        "none": dict(title="A paper nobody has indexed anywhere at all")}))
    assert found["doi"]["venue"] == "Big Data Mining and Analytics"
    assert found["title"]["venue"].endswith("Conference on Data Engineering") and found["title"]["doi"] == "10.1109/icde.2012.42"
    assert found["pre"]["venue"] == "arXiv (Cornell University)" and found["pre"]["doi"] == ""
    assert "none" not in found
    assert seen[0] == "doi:10.26599/bdma.2025.9020069"


def test_enrich_venues_looks_up_web_found_pdfs_only(monkeypatch):
    stored = {
        "pdf": dict(id="pdf", url="http://urban-computing.com/pdf/low-sampling.pdf", kind="web",
                    title="Reducing Uncertainty of Low-Sampling-Rate Trajectories", meta={}),
        "blog": dict(id="blog", url="https://example.org/blog/gnn", kind="web", title="Why graph neural networks are great", meta={}),
        "news": dict(id="news", url="https://news.example.com/markets.pdf", kind="web", title="Markets", meta={}),
        "pub": dict(id="pub", url="https://www.vldb.org/pvldb/vol15/p2733-shao.pdf", kind="web", title="D2STGNN paper here", meta={}),
    }

    class Store:
        def merge_meta(self, source_id, updates):
            stored[source_id]["meta"] = {**stored[source_id]["meta"], **updates}

        def get_source(self, source_id):
            return stored[source_id]

    asked = []

    async def lookup(items, settings=None):
        asked.append(sorted(items))
        return {"pdf": dict(venue="2012 IEEE 28th International Conference on Data Engineering", year=2012,
                            citations=300, doi="10.1109/icde.2012.42")}
    monkeypatch.setattr(runner, "venues_by_identity", lookup)
    shell = SimpleNamespace(store=Store(), settings=None)
    result = asyncio.run(runner._Runner.enrich_venues(shell, dict(stored)))
    assert asked == [["pdf"]]           # not a blog, not a 1-word title, not a publisher host
    assert source_quality(result["pdf"])["tier"] == "peer_reviewed"
    asyncio.run(runner._Runner.enrich_venues(shell, dict(stored)))
    assert len(asked) == 1
