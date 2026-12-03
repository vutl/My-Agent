"""Read-only academic metadata and encyclopedia lookups."""
from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, field
import re
import unicodedata
from typing import Any
from urllib.parse import quote
import xml.etree.ElementTree as ET

import httpx

from app.core.eval_mode import record_network
from app.tools.registry import Tool, ToolContext, ToolResult, ToolSource
from app.tools.search_providers import setting

PAPER_SOURCES = ("arxiv", "semantic_scholar", "openalex", "crossref")
_HEADERS = {"User-Agent": "AyaAssistant/1.0 (research metadata lookup)"}


@dataclass
class Paper:
    title: str
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    venue: str = ""
    citation_count: int | None = None
    abstract: str = ""
    doi: str = ""
    arxiv_id: str = ""
    pdf_url: str = ""
    url: str = ""
    providers: list[str] = field(default_factory=list)


def _doi(value: str) -> str:
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value.strip(), flags=re.I).casefold()


def _arxiv(value: str) -> str:
    return re.sub(r"v\d+$", "", re.sub(r"^https?://arxiv.org/(?:abs|pdf)/", "", value).removesuffix(".pdf"))


def _title(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())


def _combine(records: list[Paper]) -> Paper:
    """The first record keeps its values; later ones fill its empty fields."""
    target = records[0]
    for other in records[1:]:
        for name, value in asdict(other).items():
            if name == "providers":
                target.providers = list(dict.fromkeys(target.providers + value))
            elif not getattr(target, name) and value:
                setattr(target, name, value)
    return target


def merge_papers(papers: list[Paper]) -> list[Paper]:
    """Merge records of the same paper, independent of input order.

    1. Records sharing a DOI or arXiv id are one paper (transitively, so a
       record carrying both bridges its DOI and arXiv aliases).
    2. Two identified papers with the same title merge only when they are the
       only two with that title and their identifiers cannot conflict (a DOI-only
       journal version and an arXiv-only preprint).
    3. A record with no identifier joins the identified paper of the same title
       only when exactly one exists; otherwise it never borrows an identity.
    """
    for paper in papers:
        paper.doi, paper.arxiv_id = _doi(paper.doi), _arxiv(paper.arxiv_id)
        paper.authors, paper.abstract = paper.authors[:5], paper.abstract[:600]
        paper.url = paper.url or (f"https://doi.org/{paper.doi}" if paper.doi else f"https://arxiv.org/abs/{paper.arxiv_id}" if paper.arxiv_id else "")
    parent = list(range(len(papers)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        a, b = find(i), find(j)
        if a != b:
            parent[max(a, b)] = min(a, b)

    identified = [i for i, p in enumerate(papers) if p.doi or p.arxiv_id]
    seen: dict[str, int] = {}
    for i in identified:
        for key in (f"doi:{papers[i].doi}" if papers[i].doi else "", f"arxiv:{papers[i].arxiv_id}" if papers[i].arxiv_id else ""):
            if key:
                if key in seen:
                    union(seen[key], i)
                else:
                    seen[key] = i

    def identities(root: int) -> tuple[set[str], set[str]]:
        members = [i for i in identified if find(i) == root]
        return {papers[i].doi for i in members if papers[i].doi}, {papers[i].arxiv_id for i in members if papers[i].arxiv_id}

    def roots_by_title() -> dict[str, list[int]]:
        titles: dict[str, list[int]] = {}
        for i in identified:
            key = _title(papers[i].title)
            if key and find(i) not in titles.setdefault(key, []):
                titles[key].append(find(i))
        return titles

    for roots in roots_by_title().values():
        if len(roots) == 2:
            (dois_a, arxiv_a), (dois_b, arxiv_b) = identities(roots[0]), identities(roots[1])
            if not (dois_a and dois_b) and not (arxiv_a and arxiv_b):
                union(roots[0], roots[1])
    titles = roots_by_title()
    untitled_groups: dict[str, int] = {}
    for i, paper in enumerate(papers):
        if paper.doi or paper.arxiv_id:
            continue
        key = _title(paper.title)
        candidates = titles.get(key, []) if key else []
        if len(candidates) == 1:
            union(candidates[0], i)
        elif key and not candidates:
            if key in untitled_groups:
                union(untitled_groups[key], i)
            else:
                untitled_groups[key] = i
    groups: dict[int, list[Paper]] = {}
    for i, paper in enumerate(papers):
        groups.setdefault(find(i), []).append(paper)
    return [_combine(records) for _, records in sorted(groups.items())]


async def _get(client: httpx.AsyncClient, url: str, **kwargs) -> httpx.Response:
    record_network(url, "research_search")
    response = await client.get(url, **kwargs)
    response.raise_for_status()
    return response


def _year(value: Any) -> int | None:
    try:
        return int(str(value)[:4])
    except (ValueError, TypeError):
        return None


async def _papers(source: str, query: str, count: int, year: int | None, settings: Any) -> list[Paper]:
    async with httpx.AsyncClient(timeout=15, headers=_HEADERS) as client:
        if source == "arxiv":
            response = await _get(client, "https://export.arxiv.org/api/query", params={
                "search_query": "all:" + query + (f" AND submittedDate:[{year}01010000 TO 999912312359]" if year else ""),
                "max_results": count})
            ns = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
            result = []
            for entry in ET.fromstring(response.text).findall("a:entry", ns):
                url = entry.findtext("a:id", "", ns)
                result.append(Paper(title=" ".join(entry.findtext("a:title", "", ns).split()),
                    authors=[x.findtext("a:name", "", ns) for x in entry.findall("a:author", ns)][:5],
                    year=_year(entry.findtext("a:published", "", ns)),
                    venue=entry.findtext("x:journal_ref", "", ns),
                    abstract=" ".join(entry.findtext("a:summary", "", ns).split())[:600],
                    doi=entry.findtext("x:doi", "", ns), arxiv_id=_arxiv(url), url=url,
                    pdf_url=next((x.get("href", "") for x in entry.findall("a:link", ns) if x.get("title") == "pdf" or x.get("type") == "application/pdf"), ""),
                    providers=[source]))
            return result
        headers = {}
        if source == "semantic_scholar":
            key = setting(settings, "semantic_scholar_api_key")
            if key:
                headers["x-api-key"] = key
            params = {"query": query, "limit": count,
                      "fields": "title,authors,year,venue,citationCount,abstract,externalIds,openAccessPdf,url"}
            if year:
                params["year"] = f"{year}-"
            data = (await _get(client, "https://api.semanticscholar.org/graph/v1/paper/search", params=params, headers=headers)).json()
            return [Paper(title=x.get("title") or "", authors=[a.get("name", "") for a in x.get("authors", [])][:5],
                year=x.get("year"), venue=x.get("venue") or "", citation_count=x.get("citationCount"),
                abstract=(x.get("abstract") or "")[:600], doi=(x.get("externalIds") or {}).get("DOI") or "",
                arxiv_id=(x.get("externalIds") or {}).get("ArXiv") or "", pdf_url=(x.get("openAccessPdf") or {}).get("url") or "",
                url=x.get("url") or "", providers=[source]) for x in data.get("data", [])]
        if source == "openalex":
            params = {"search": query, "per-page": count}
            if year:
                params["filter"] = f"from_publication_date:{year}-01-01"
            if mailto := setting(settings, "openalex_mailto"):
                params["mailto"] = mailto
            if key := setting(settings, "openalex_api_key"):
                headers["Authorization"] = f"Bearer {key}"
            data = (await _get(client, "https://api.openalex.org/works", params=params, headers=headers)).json()
            result = []
            for x in data.get("results", []):
                abstract = x.get("abstract_inverted_index") or {}
                words = sorted((position, word) for word, positions in abstract.items() for position in positions)
                location = x.get("primary_location") or {}
                oa = x.get("best_oa_location") or {}
                result.append(Paper(title=x.get("display_name") or x.get("title") or "",
                    authors=[(a.get("author") or {}).get("display_name", "") for a in x.get("authorships", [])][:5],
                    year=x.get("publication_year"), venue=(location.get("source") or {}).get("display_name") or "",
                    citation_count=x.get("cited_by_count"), abstract=" ".join(w for _, w in words)[:600],
                    doi=x.get("doi") or "", pdf_url=oa.get("pdf_url") or location.get("pdf_url") or "",
                    url=location.get("landing_page_url") or x.get("doi") or x.get("id") or "", providers=[source]))
            return result
        params = {"query": query, "rows": count}
        if year:
            params["filter"] = f"from-pub-date:{year}-01-01"
        data = (await _get(client, "https://api.crossref.org/works", params=params)).json()
        result = []
        for x in (data.get("message") or {}).get("items", []):
            dates = (x.get("published") or x.get("issued") or {}).get("date-parts") or [[]]
            result.append(Paper(title=next(iter(x.get("title") or []), ""),
                authors=[a.get("name") or " ".join(filter(None, [a.get("given"), a.get("family")])) for a in x.get("author", [])][:5],
                year=dates[0][0] if dates[0] else None, venue=next(iter(x.get("container-title") or []), ""),
                citation_count=x.get("is-referenced-by-count"), abstract=re.sub("<[^>]+>", "", x.get("abstract") or "")[:600],
                doi=x.get("DOI") or "", url=x.get("URL") or "",
                pdf_url=next((link.get("URL", "") for link in x.get("link", []) if link.get("content-type") == "application/pdf"), ""),
                providers=[source]))
        return result


ARXIV_ID = re.compile(r"(?:arxiv\.org/(?:abs|pdf)/|ar5iv(?:\.labs\.arxiv)?\.org/(?:abs|html)/|arxiv\.)(\d{4}\.\d{4,5})", re.I)


def arxiv_id(url: str) -> str:
    """The new-style arXiv id in an arXiv, ar5iv or arXiv-DOI URL ('' otherwise)."""
    match = ARXIV_ID.search(url or "")
    return match.group(1) if match else ""


async def published_venues(ids: list[str], settings=None) -> dict[str, dict]:
    """Where arXiv papers were published, from OpenAlex (which merges a preprint with its journal or
    conference version): {arxiv id: {venue, year, citations, doi}}; venue is '' when only the preprint
    is known. Unknown ids are left out. One request per 50 ids."""
    found = {}
    ids = list(dict.fromkeys(i for i in ids if re.fullmatch(r"\d{4}\.\d{4,5}", i or "")))
    params_base = {"select": "doi,publication_year,cited_by_count,locations", "per-page": 50}
    if mailto := setting(settings, "openalex_mailto"):
        params_base["mailto"] = mailto
    headers = dict(_HEADERS)
    if key := setting(settings, "openalex_api_key"):
        headers["Authorization"] = f"Bearer {key}"
    async with httpx.AsyncClient(timeout=20, headers=headers, follow_redirects=True) as client:
        for start in range(0, len(ids), 50):
            batch = ids[start:start + 50]
            params = {**params_base, "filter": "doi:" + "|".join(f"10.48550/arxiv.{i}" for i in batch)}
            data = (await _get(client, "https://api.openalex.org/works", params=params)).json()
            for work in data.get("results", []):
                locations = work.get("locations") or []
                matched = {arxiv_id(l.get("landing_page_url") or "") or arxiv_id(l.get("pdf_url") or "") for l in locations}
                matched |= {arxiv_id(work.get("doi") or "")}
                published = next((l for l in locations if (l.get("source") or {}).get("type") in {"journal", "conference"}
                                  and l.get("version") == "publishedVersion"), None)
                record = dict(venue=((published or {}).get("source") or {}).get("display_name") or "",
                              year=work.get("publication_year"), citations=work.get("cited_by_count"),
                              doi=_doi(work.get("doi") or "") if published else "")
                for identity in matched & set(batch):
                    found[identity] = record
    return found


DOI_IN_URL = re.compile(r"\b(10\.\d{4,9}/[^\s?#&]+)", re.I)
_REPOSITORY = re.compile(r"arxiv|biorxiv|medrxiv|ssrn|research square|preprint|techrxiv|chemrxiv|openreview", re.I)


def doi_in_url(url: str) -> str:
    """The DOI embedded in a publisher URL ('…/article_pdf/10.26599/BDMA.2025.9020069.pdf'), or ''."""
    match = DOI_IN_URL.search(url or "")
    return re.sub(r"(?:\.pdf|\.full|/full|/pdf|/abstract)$", "", match.group(1), flags=re.I).rstrip(".").casefold() if match else ""


def _title_matches(wanted: str, found: str) -> bool:
    """Same title after normalising case and punctuation; a search-result title cut with '...' matches by prefix."""
    cut = bool(re.search(r"(?:\.\.\.|…)\s*$", wanted or ""))
    wanted, found = _title(re.sub(r"(?:\.\.\.|…)\s*$", "", wanted or "")), _title(found or "")
    if len(wanted) < 20 or not found:
        return False
    return found.startswith(wanted) if cut else found == wanted


def _work_record(work: dict) -> dict:
    """{venue, year, citations, doi} of an OpenAlex work: the journal or conference it was published in,
    else the preprint server it is on; venue '' when neither is known."""
    locations = [l for l in [work.get("primary_location") or {}, *(work.get("locations") or [])] if l]
    published = next((l for l in locations if (l.get("source") or {}).get("type") in {"journal", "conference"}
                      and l.get("version") in (None, "publishedVersion")), None)
    repository = next((l for l in locations if _REPOSITORY.search((l.get("source") or {}).get("display_name") or "")), None)
    venue = ((published or repository or {}).get("source") or {}).get("display_name") or ""
    return dict(venue=venue, year=work.get("publication_year"), citations=work.get("cited_by_count"),
                doi=_doi(work.get("doi") or "") if published else "")


async def venues_by_identity(items: dict[str, dict], settings=None, *, concurrency: int = 4) -> dict[str, dict]:
    """Where papers found by web search were published, from OpenAlex: items are {key: {doi?, title?}}.
    A DOI is looked up directly (one request per 50); otherwise the title is searched and only an exact
    title match counts, so a different paper never lends its venue. Returns {key: record} for papers found."""
    found: dict[str, dict] = {}
    base = {}
    if mailto := setting(settings, "openalex_mailto"):
        base["mailto"] = mailto
    headers = dict(_HEADERS)
    if key := setting(settings, "openalex_api_key"):
        headers["Authorization"] = f"Bearer {key}"
    select = "display_name,doi,publication_year,cited_by_count,primary_location,locations"
    by_doi = {item["doi"].casefold(): key for key, item in items.items() if item.get("doi")}
    by_title = {key: item["title"] for key, item in items.items() if not item.get("doi") and item.get("title")}
    async with httpx.AsyncClient(timeout=20, headers=headers, follow_redirects=True) as client:
        dois = list(by_doi)
        for start in range(0, len(dois), 50):
            params = {**base, "select": select, "per-page": 50,
                      "filter": "doi:" + "|".join(dois[start:start + 50])}
            data = (await _get(client, "https://api.openalex.org/works", params=params)).json()
            for work in data.get("results", []):
                key = by_doi.get(_doi(work.get("doi") or ""))
                if key:
                    found[key] = _work_record(work)
        gate = asyncio.Semaphore(concurrency)

        async def one(key, title):
            async with gate:
                query = re.sub(r"(?:\.\.\.|…)\s*$", "", title).strip()
                params = {**base, "select": select, "per-page": 5, "search": query}
                try:
                    data = (await _get(client, "https://api.openalex.org/works", params=params)).json()
                except (httpx.HTTPError, ValueError):
                    return
                work = next((w for w in data.get("results", []) if _title_matches(title, w.get("display_name") or "")), None)
                if work:
                    found[key] = _work_record(work)

        await asyncio.gather(*(one(key, title) for key, title in by_title.items()))
    return found


class _PaperResults(list):
    """List core result retaining adapter health for the existing tool receipt."""
    def __init__(self, papers, providers):
        super().__init__(papers)
        self.providers = providers


async def find_papers(query: str, count: int = 8, year_from: int | None = None,
                      sources=None, settings=None) -> list[Paper]:
    selected = list(dict.fromkeys(x for x in (sources if sources is not None else PAPER_SOURCES) if x in PAPER_SOURCES))
    results = await asyncio.gather(*(_papers(x, query, count, year_from, settings)
                                     for x in selected), return_exceptions=True)
    papers = merge_papers([p for result in results if isinstance(result, list) for p in result])
    if year := year_from:
        papers = [p for p in papers if p.year is not None and p.year >= year]
    papers = papers[:count]
    return _PaperResults(papers, [name for name, result in zip(selected, results) if isinstance(result, list)])


async def search_papers(arguments: dict[str, Any], context: ToolContext) -> ToolResult:
    query = " ".join(str(arguments.get("query") or "").split())[:300]
    if not query:
        return ToolResult("Empty query.", "Thiếu từ khóa tìm bài báo", ok=False)
    count = max(1, min(int(arguments.get("max_results") or 8), 20))
    selected = list(dict.fromkeys(x for x in arguments.get("sources", PAPER_SOURCES) if x in PAPER_SOURCES))
    papers = await find_papers(query, count, arguments.get("year_from"), selected, context.settings)
    used = getattr(papers, "providers", list(dict.fromkeys(name for paper in papers for name in paper.providers)))
    content = []
    for i, paper in enumerate(papers, 1):
        content.append(f"{i}. {paper.title}\nAuthors: {', '.join(paper.authors)}; year: {paper.year}; venue: {paper.venue}; citations: {paper.citation_count}\n"
                       f"{paper.abstract}\nDOI: {paper.doi}; arXiv: {paper.arxiv_id}\nLanding: {paper.url}\nPDF: {paper.pdf_url}")
    return ToolResult("\n\n".join(content) or "No papers found.", f"Tìm bài báo — {len(papers)} kết quả",
        sources=[ToolSource(title=p.title, url=p.url, snippet=p.abstract) for p in papers if p.url],
        untrusted=True, ok=bool(used),
        data={"query": query, "papers": [asdict(p) for p in papers],
              "providers": used})


async def wikipedia(arguments: dict[str, Any], context: ToolContext) -> ToolResult:
    query = " ".join(str(arguments.get("query") or "").split())[:300]
    lang = "vi" if arguments.get("lang", "vi") == "vi" else "en"
    if not query:
        return ToolResult("Empty query.", "Thiếu từ khóa Wikipedia", ok=False)
    base = f"https://{lang}.wikipedia.org"
    try:
        async with httpx.AsyncClient(timeout=15, headers=_HEADERS) as client:
            response = await _get(client, base + "/w/rest.php/v1/search/page", params={"q": query, "limit": 3})
            pages = response.json().get("pages", [])[:3]
            results = await asyncio.gather(*(_get(client, base + "/api/rest_v1/page/summary/" + quote(p.get("key") or p["title"], safe=""))
                                             for p in pages), return_exceptions=True)
        sources, content = [], []
        for result in results:
            if isinstance(result, BaseException):
                continue
            item = result.json()
            title, extract = str(item.get("title") or ""), str(item.get("extract") or "")
            url = ((item.get("content_urls") or {}).get("desktop") or {}).get("page") or base + "/wiki/" + quote(title)
            sources.append(ToolSource(title=title, url=url, snippet=extract[:600]))
            content.append(f"{title} ({url})\n{extract[:4000]}")
        return ToolResult("\n\n".join(content) or "No results.", f"Wikipedia — {len(sources)} kết quả", sources=sources, untrusted=True)
    except Exception:
        return ToolResult("Wikipedia lookup failed.", "Không tra được Wikipedia", ok=False, untrusted=True)


SEARCH_PAPERS = Tool(name="search_papers", label="Tìm bài báo khoa học", group="research", rate_limit=(20, 60.0),
    description="Search arXiv, Semantic Scholar, OpenAlex and Crossref for papers. Returns metadata and open PDF URLs to read with web_fetch.",
    parameters={"type": "object", "properties": {"query": {"type": "string"},
        "max_results": {"type": "integer", "minimum": 1, "maximum": 20, "default": 8},
        "year_from": {"type": "integer", "minimum": 1},
        "sources": {"type": "array", "items": {"type": "string", "enum": list(PAPER_SOURCES)}}}, "required": ["query"]}, handler=search_papers)
WIKIPEDIA = Tool(name="wikipedia", label="Tra Wikipedia", group="research", rate_limit=(20, 60.0),
    description="Search Vietnamese or English Wikipedia and read the top three summaries for background context.",
    parameters={"type": "object", "properties": {"query": {"type": "string"}, "lang": {"type": "string", "enum": ["vi", "en"], "default": "vi"}},
                "required": ["query"]}, handler=wikipedia)
