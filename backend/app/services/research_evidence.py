"""Ordered quote matching shared by evidence extraction and provenance checks."""
from functools import lru_cache
import re
import unicodedata


# Conservative lexical guard: generated measurements remain generated when the
# model spells them out, omits the numbers array, or describes a multiplier.
QUANTITATIVE_WORDS = re.compile(
    r"\b(?:(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|"
    r"forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|trillion)(?:s|fold)?|"
    r"first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|"
    r"eleventh|twelfth|thirteenth|fourteenth|fifteenth|sixteenth|seventeenth|eighteenth|nineteenth|"
    r"twentieth|thirtieth|fortieth|fiftieth|sixtieth|seventieth|eightieth|ninetieth|hundredth|thousandth|"
    r"once|twice|thrice|double[ds]?|doubling|triple[ds]?|tripling|quadruple[ds]?|"
    r"half|halves|halving|quarter|quarters|thirds|fractions?|ratios?|percent(?:age)?s?|per\s+cent|"
    r"single|pair|couple|fold|dozen|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười|trăm|nghìn|ngàn|"
    r"triệu|tỷ|nửa|gấp|phần\s+trăm|tỉ\s+lệ|tỷ\s+lệ)\b", re.IGNORECASE)


@lru_cache(maxsize=64)
def _keyed(normal_text):
    return proof_key(normal_text)


def quantitative_visual_claim(card):
    text = unicodedata.normalize("NFKC", card["claim"] + " " + card["quote"])
    return bool(card.get("numbers") or re.search(r"\d|[%‰¼½¾⅓⅔]", text) or QUANTITATIVE_WORDS.search(text))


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


def proof_key(text):
    """(key, index) for matching normalised text across PDF extraction gaps inside words.

    PDF text layers split words: "th e terrestrial", "networ k", "UA V", "mul- ti". The key drops a
    space between two letters and a hyphen (with an optional space) between two letters, on the quote
    and the page alike, so a verbatim quote still matches. Only letters are joined: digits keep their
    spaces, so "1 0.5" (table 1, value 0.5) never becomes "10.5". Case is kept. ``index[k]`` is the
    position in ``text`` of key character ``k``.
    """
    key, index = [], []
    length = len(text)
    i = 0
    while i < length:
        char = text[i]
        if char in " -" and key and key[-1].isalpha():
            j = i + 1 if char == " " else i + 1 + (i + 1 < length and text[i + 1] == " ")
            if j < length and text[j].isalpha() and (char == "-" or text[j] != " "):
                i = j
                continue
        key.append(char)
        index.append(i)
        i += 1
    return "".join(key), index


def quote_matches(quote, text):
    """Return ordered [start,end] spans (in normalised text), including every ellipsis fragment."""
    raw_parts = [p.strip() for p in normalise(quote).split("...") if p.strip()]
    if not raw_parts:
        return []
    normal_text = normalise(text)
    haystack, index = _keyed(normal_text)
    parts = [proof_key(part)[0] for part in raw_parts]
    if len(parts) > 20:
        return [[], []]  # fail closed on pathological quote expressions
    positions = []
    for part in parts:
        found, offset = [], 0
        while len(found) <= 256:
            position = haystack.find(part, offset)
            if position < 0:
                break
            found.append((index[position], index[position + len(part) - 1] + 1))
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
    if span["origin"] == "vision" and quantitative_visual_claim(card):
        # A value anywhere else in a paper (references, page numbers, another
        # condition) cannot independently support a generated measurement.
        return None, "vision_numeric_requires_native_support"
    return [{**{key: span.get(key) for key in ("origin", "source_id", "page", "locator", "asset_id")},
             "quote_ranges": ranges}], None
