"""Source quality for research: what kind of source it is, and how much weight it can carry.

Signals come from the scholarly metadata the paper search already returns (venue, DOI, year,
citations, providers) and from the URL; nothing is fetched here.

Tiers, strongest first:
- ``peer_reviewed``: a journal or conference paper (a venue that is not a preprint server, or a
  publisher's site);
- ``official``: standards bodies, government, universities, a project's own documentation;
- ``preprint``: arXiv and other preprint servers (not peer reviewed yet);
- ``library``: the user's own documents;
- ``web``: news, blogs, vendors, forums, encyclopedias;
- ``low``: bot-check or near-empty pages, retracted papers.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

PREPRINT_HOSTS = ("arxiv.org", "biorxiv.org", "medrxiv.org", "ssrn.com", "researchsquare.com", "preprints.org",
                  "techrxiv.org", "chemrxiv.org", "osf.io", "openreview.net", "hal.science", "zenodo.org")
PREPRINT_VENUE = re.compile(r"arxiv|biorxiv|medrxiv|ssrn|research square|preprint|techrxiv|chemrxiv|openreview|"
                            r"zenodo|hal\b|corr\b", re.I)
PUBLISHER_HOSTS = ("ieeexplore.ieee.org", "dl.acm.org", "link.springer.com", "sciencedirect.com", "nature.com",
                   "science.org", "mdpi.com", "proceedings.mlr.press", "openaccess.thecvf.com", "aclanthology.org",
                   "papers.nips.cc", "proceedings.neurips.cc", "neurips.cc", "ojs.aaai.org", "onlinelibrary.wiley.com",
                   "tandfonline.com", "iopscience.iop.org", "frontiersin.org", "pnas.org", "cell.com", "jmlr.org",
                   "isca-archive.org", "ijcai.org", "aaai.org", "usenix.org", "plos.org", "bmj.com", "thelancet.com",
                   "nejm.org", "cambridge.org", "academic.oup.com", "sagepub.com", "hindawi.com", "elsevier.com",
                   "computer.org", "researchgate.net", "vldb.org", "sciopen.com", "igi-global.com", "emerald.com",
                   "worldscientific.com", "degruyter.com", "ascelibrary.org", "inderscience.com", "jstage.jst.go.jp",
                   "pubs.acs.org", "pubs.rsc.org", "journals.aps.org", "theiet.org", "biomedcentral.com")
OFFICIAL_SUFFIXES = (".gov", ".gov.vn", ".gov.uk", ".edu", ".edu.vn", ".ac.uk", ".ac.kr", ".ac.jp", ".int", ".mil")
OFFICIAL_HOSTS = ("3gpp.org", "ietf.org", "w3.org", "iso.org", "itu.int", "who.int", "europa.eu", "oecd.org",
                  "un.org", "nist.gov", "python.org", "pytorch.org", "kernel.org", "rust-lang.org")
REFERENCE_HOSTS = ("wikipedia.org",)
PLACEHOLDER = re.compile(r"^\s*(?:client challenge|just a moment|attention required|access denied|security check|"
                         r"are you a robot|captcha|untitled)\b", re.I)
TIERS = ("peer_reviewed", "official", "preprint", "library", "web", "low")
LABELS = {
    "vi": {"peer_reviewed": "bài báo có bình duyệt", "official": "tài liệu chính thức", "preprint": "preprint (chưa bình duyệt)",
           "library": "thư viện của cậu", "web": "trang web", "low": "nguồn yếu", "citations": "trích dẫn"},
    "en": {"peer_reviewed": "peer-reviewed paper", "official": "official document", "preprint": "preprint (not peer reviewed)",
           "library": "your library", "web": "web page", "low": "weak source", "citations": "citations"},
}


def _host(url: str) -> str:
    return (urlparse(url or "").netloc or "").casefold().removeprefix("www.")


def _on(host: str, names) -> bool:
    return any(host == name or host.endswith("." + name) for name in names)


def source_quality(source: dict) -> dict:
    """{tier, venue, year, citations, reasons} for a research source (a stored row or a search hit)."""
    meta = source.get("meta") or {}
    host = _host(source.get("url", ""))
    venue = str(meta.get("venue") or "").strip()
    citations = meta.get("citations")
    year = meta.get("year") or (str(source.get("published") or "")[:4] if source.get("published") else None)
    reasons = []
    if source.get("kind") == "library":
        tier = "library"
    elif meta.get("retracted"):
        tier, reasons = "low", ["retracted"]
    elif PLACEHOLDER.match(str(source.get("title") or "")) and not venue:
        tier, reasons = "low", ["bot-check or placeholder page"]
    elif source.get("status") == "read" and source.get("kind") == "web" and 0 < int(source.get("chars") or 0) < 400:
        tier, reasons = "low", ["near-empty page"]
    elif venue and not PREPRINT_VENUE.search(venue):
        tier, reasons = "peer_reviewed", [f"venue: {venue}"]
    elif _on(host, PUBLISHER_HOSTS) and not (venue and PREPRINT_VENUE.search(venue)):
        tier, reasons = "peer_reviewed", [f"publisher: {host}"]
    elif _on(host, PREPRINT_HOSTS) or (venue and PREPRINT_VENUE.search(venue)):
        tier, reasons = "preprint", [venue or host]
    elif host.endswith(OFFICIAL_SUFFIXES) or _on(host, OFFICIAL_HOSTS):
        tier, reasons = "official", [host]
    else:
        tier, reasons = "web", [host] if host else []
    if isinstance(citations, int) and citations >= 0:
        reasons.append(f"{citations} citations")
    if _on(host, REFERENCE_HOSTS):
        reasons.append("tertiary reference")
    return {"tier": tier, "venue": venue or None, "year": int(year) if str(year or "").isdigit() else None,
            "citations": citations if isinstance(citations, int) else None, "reasons": reasons}


def quality_label(quality: dict, language: str = "vi") -> str:
    """'bài báo có bình duyệt · IEEE TVT · 2026 · 12 trích dẫn'."""
    words = LABELS["vi" if str(language).startswith("vi") else "en"]
    parts = [words[quality["tier"]]]
    if quality.get("venue") and quality["tier"] in ("peer_reviewed", "preprint"):
        parts.append(quality["venue"][:60])
    if quality.get("year"):
        parts.append(str(quality["year"]))
    if quality.get("citations") is not None:
        parts.append(f"{quality['citations']} {words['citations']}")
    return " · ".join(parts)


def quality_summary(sources: list[dict], language: str = "vi") -> str:
    """'7 bài báo có bình duyệt, 4 preprint (chưa bình duyệt), 2 trang web'."""
    words = LABELS["vi" if str(language).startswith("vi") else "en"]
    counts = {tier: 0 for tier in TIERS}
    for source in sources:
        counts[source_quality(source)["tier"]] += 1
    return ", ".join(f"{count} {words[tier]}" for tier, count in counts.items() if count)
