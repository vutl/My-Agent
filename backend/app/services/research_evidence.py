"""Ordered quote matching shared by evidence extraction and provenance checks."""
from functools import lru_cache
import re
import unicodedata


def normalise(text):
    """Typography-only normalisation for proof matching.

    Case is part of the evidence: "5 mW" and "5 MW" are different measurements,
    so a quote only counts as verbatim when its letters match the page exactly.
    Whitespace, quote marks, dashes and compatibility forms are still folded,
    because they differ between a PDF's glyphs and the text a model copies.
    Case-insensitive comparison belongs to retrieval and ranking, not proof.
    """
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(str.maketrans({c: '"' for c in '“”„‟'} | {c: "'" for c in '‘’‚‛'} |
                                      {c: "-" for c in '‐‑‒–—−'}))
    return " ".join(text.split())


def quote_matches(quote, text):
    """Return ordered [start,end] spans, including every ellipsis fragment."""
    parts = [p.strip() for p in normalise(quote).split("...") if p.strip()]
    if not parts:
        return []
    haystack = normalise(text)
    if len(parts) > 20:
        return [[], []]  # fail closed on pathological quote expressions
    positions = []
    for part in parts:
        found, offset = [], 0
        while len(found) <= 256:
            position = haystack.find(part, offset)
            if position < 0:
                break
            found.append((position, position + len(part)))
            offset = position + 1
        if not found:
            return []
        positions.append(found)
    if any(len(found) > 256 for found in positions):
        return [[], []]

    @lru_cache(maxsize=None)
    def paths(index, offset):
        if index == len(parts):
            return [()]
        result = []
        for start, end in positions[index]:
            if start < offset:
                continue
            for suffix in paths(index + 1, end):
                result.append(((start, end), *suffix))
                if len(result) == 2:
                    return result
        return result

    return [list(path) for path in paths(0, 0)]


def card_provenance(card, spans):
    candidates = []
    for span in spans:
        matches = quote_matches(card["quote"], span["text"])
        if len(matches) > 1:
            return None, "ambiguous_quote"
        if matches:
            candidates.append((span, matches[0]))
    if not candidates:
        return None, "mixed_or_missing_origin"
    # A caption/table can also be printed on its native page. The more precise
    # native span disambiguates that page, but cannot pick between assets/pages.
    specific = [(s, m) for s, m in candidates if s["origin"] in {"native_caption", "native_table"}]
    if specific:
        locations = {(s.get("source_id"), s.get("page")) for s, _ in specific}
        candidates = [(s, m) for s, m in candidates if s["origin"] != "native_page" or
                      (s.get("source_id"), s.get("page")) not in locations]
    if len(candidates) != 1:
        return None, "ambiguous_quote"
    span, ranges = candidates[0]
    if span["origin"] == "vision" and (re.search(r"\d", card["claim"] + card["quote"]) or card.get("numbers")):
        # A value anywhere else in a paper (references, page numbers, another
        # condition) cannot independently support a generated measurement.
        return None, "vision_numeric_requires_native_support"
    return [{**{key: span.get(key) for key in ("origin", "source_id", "page", "locator", "asset_id")},
             "quote_ranges": ranges}], None
