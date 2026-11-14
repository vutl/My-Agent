"""Offline scholarly navigation. Candidates are untrusted URLs, never requests."""
from html.parser import HTMLParser
import re
from urllib.parse import parse_qs, urlencode, urljoin, urlparse


def scholarly_identity(url):
    """Version-preserving landing/PDF merge key, or None for unknown publishers."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
        return None
    try:
        if parsed.port not in {None, 80, 443}:
            return None
    except ValueError:
        return None
    host, path = (parsed.hostname or "").lower(), parsed.path.rstrip("/")
    if host in {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}:
        match = re.fullmatch(r"/(?:abs|pdf)/(.+?)(?:\.pdf)?", path)
        if match:
            return "arxiv:" + match[1]
    if host in {"openreview.net", "www.openreview.net"} and path in {"/forum", "/pdf"}:
        identity = parse_qs(parsed.query).get("id", [])
        if len(identity) == 1:
            return "openreview:" + identity[0]
    if host == "aclanthology.org" and path:
        return "acl:" + path.removesuffix(".pdf")
    if host in {"pmc.ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov"}:
        match = re.match(r"/(?:pmc/)?articles/(PMC\d+)(?:/|$)", path)
        if match:
            return "pmc:" + match[1]
    return None


class _PDFMeta(HTMLParser):
    def __init__(self, base):
        super().__init__()
        self.base, self.urls = base, []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and attrs.get("name", "").lower() == "citation_pdf_url" and attrs.get("content"):
            self.urls.append(urljoin(self.base, attrs["content"]))
        if tag == "a" and attrs.get("href") and scholarly_identity(self.base or ""):
            target = urljoin(self.base, attrs["href"])
            if urlparse(target).path.lower().endswith(".pdf"):
                self.urls.append(target)


def scholarly_pdf_links(url, html=""):
    parsed = urlparse(url)
    identity = scholarly_identity(url)
    candidates = []
    if identity:
        kind, value = identity.split(":", 1)
        if kind == "arxiv":
            candidates.append("https://arxiv.org/pdf/" + value)
        elif kind == "openreview":
            candidates.append("https://openreview.net/pdf?" + urlencode({"id": value}))
        elif kind == "acl":
            candidates.append("https://aclanthology.org" + value + ".pdf")
        # PMC's actual PDF filename is selected from HTML, never guessed.
    parser = _PDFMeta(url)
    parser.feed(html)
    candidates = parser.urls + candidates
    return tuple(dict.fromkeys(target for target in candidates
        if urlparse(target).scheme in {"http", "https"} and target != url))


def scholarly_conflict(original, fetched):
    """Unversioned identity can resolve; explicit paper/revision conflicts cannot."""
    a, b = scholarly_identity(original), scholarly_identity(fetched)
    if not a or not b or a.split(":", 1)[0] != b.split(":", 1)[0]:
        return False
    if a.startswith("arxiv:"):
        if re.sub(r"v\d+$", "", a) != re.sub(r"v\d+$", "", b):
            return True
        return bool(re.search(r"v\d+$", a) and re.search(r"v\d+$", b) and a != b)
    return a != b
