"""Ordered, ambiguity-aware option matching, also implemented in the browser extension."""
from __future__ import annotations

import re
import unicodedata

from app.career.geography import normalize

_PLACE_WORDS = r"thanh pho|municipality|prefecture|province|region|state|city|tp|tinh|quan|huyen"
_PLACE_PREFIX = re.compile(rf"^(?:(?:{_PLACE_WORDS})(?: |$)|(?:특별시|광역시|시|도) )")
_PLACE_SUFFIX = re.compile(rf"(?:(?:^| )(?:{_PLACE_WORDS})|특별시|광역시|시|도)$")
_YES = {"yes", "y", "true", "co", "예", "네"}
_NO = {"no", "n", "false", "khong", "아니요"}


def _normalized(label: str) -> str:
    return unicodedata.normalize("NFC", normalize(label))


def _compact(label: str) -> str:
    return "".join(char for char in label.replace("đ", "d") if char.isalnum())


def _place(label: str) -> str:
    label = " ".join(label.replace("_", " ").split())
    while label:
        stripped = _PLACE_SUFFIX.sub("", _PLACE_PREFIX.sub("", label)).strip()
        if stripped == label:
            break
        label = stripped
    return _compact(label)


def _polarity(word: str) -> bool | None:
    if word in _YES:
        return True
    if word in _NO:
        return False
    return None


def first_polarity(label: str) -> bool | None:
    return _polarity(re.split(r"[ _]", _normalized(label), maxsplit=1)[0])


def match_label(options: list[str], wanted: str) -> str | None:
    target = _normalized(wanted)
    if not target or not _compact(target):
        return None
    labels = [_normalized(option) for option in options]
    for transform in (lambda label: label, _compact, _place):
        key = transform(target)
        matches = [i for i, label in enumerate(labels) if key and transform(label) == key]
        if matches:
            return options[matches[0]] if len(matches) == 1 else None
    polarity = _polarity(target)
    if polarity is not None:
        matches = [i for i, option in enumerate(options) if first_polarity(option) == polarity]
        if matches:
            return options[matches[0]] if len(matches) == 1 else None
    matches = [i for i, label in enumerate(labels) if len(label) >= 4 and (target in label or label in target)]
    return options[matches[0]] if len(matches) == 1 else None
