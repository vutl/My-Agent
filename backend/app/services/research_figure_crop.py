"""Re-crop a paper figure from its PDF page when the parser's crop cut it off.

The parser sometimes crops only one panel of a wide figure, or half of it. The page itself still
holds the whole figure, so it is rebuilt from the page layout:

1. find the caption ("Fig. 2. ...") on the page;
2. the figure is the graphics (vector drawings and raster images) between the caption and the
   nearest body-text paragraph on its side, together with the short labels inside that band;
3. the column is the caption's column, or the full width when the caption or the graphics span
   both columns.

Only the PDF's own layout is used; nothing is guessed from the picture.
"""
from __future__ import annotations

from pathlib import Path
import re

CAPTION_START = re.compile(r"^\s*(fig(?:ure)?\.?|hình)\s*(\d+)", re.I)
BODY_WORDS = 18          # a text block with this many words in running lines is body text, not a label
PAD = 4.0


def _words(text: str) -> int:
    return len(text.split())


def _caption_block(page, caption: str):
    """The text block that starts the figure's caption on this page."""
    match = CAPTION_START.match(caption or "")
    if not match:
        return None
    number = match.group(2)
    head = " ".join(caption.split())[:60].casefold()
    best = None
    for block in page.get_text("blocks"):
        x0, y0, x1, y1, text = block[:5]
        flat = " ".join(text.split())
        start = CAPTION_START.match(flat)
        if not start or start.group(2) != number:
            continue
        score = sum(a == b for a, b in zip(flat.casefold(), head))
        if best is None or score > best[0]:
            best = (score, (x0, y0, x1, y1))
    return best[1] if best else None


def figure_region(page, caption: str):
    """(x0, y0, x1, y1) of the whole figure on the page, or None when the layout does not show it."""
    found = _caption_block(page, caption)
    if found is None:
        return None
    cx0, cy0, cx1, cy1 = found
    width, height = page.rect.width, page.rect.height
    graphics = [tuple(d["rect"]) for d in page.get_drawings() if d.get("rect") is not None]
    graphics += [tuple(info["bbox"]) for info in page.get_image_info()]
    graphics = [g for g in graphics if (g[2] - g[0]) * (g[3] - g[1]) > 4 and (g[2] - g[0]) < width * 0.98]
    blocks = [(b[0], b[1], b[2], b[3], " ".join(b[4].split())) for b in page.get_text("blocks")]

    def overlaps_x(a0, a1, b0, b1):
        return min(a1, b1) - max(a0, b0) > 0

    def is_body(block):
        x0, y0, x1, y1, text = block
        lines = max(1, round((y1 - y0) / 11))
        inside_graphic = any(g[0] - 2 <= x0 and x1 <= g[2] + 2 and g[1] - 2 <= y0 and y1 <= g[3] + 2 for g in graphics)
        return _words(text) >= BODY_WORDS and lines >= 2 and not inside_graphic and not CAPTION_START.match(text)

    def region(side, left, right):
        """Graphics between the caption and the nearest body paragraph above (side=-1) or below (+1)."""
        if side < 0:
            limit = max([b[3] for b in blocks if is_body(b) and b[3] <= cy0 + 1 and overlaps_x(b[0], b[2], left, right)],
                        default=page.rect.y0 + 20)
            band = [g for g in graphics if g[1] >= limit - 1 and g[3] <= cy0 + 2 and overlaps_x(g[0], g[2], left, right)]
        else:
            limit = min([b[1] for b in blocks if is_body(b) and b[1] >= cy1 - 1 and overlaps_x(b[0], b[2], left, right)],
                        default=page.rect.y1 - 20)
            band = [g for g in graphics if g[1] >= cy1 - 2 and g[3] <= limit + 1 and overlaps_x(g[0], g[2], left, right)]
        if not band:
            return None
        x0, y0 = min(g[0] for g in band), min(g[1] for g in band)
        x1, y1 = max(g[2] for g in band), max(g[3] for g in band)
        # Labels and legends inside the figure's box are part of it.
        for b in blocks:
            if not is_body(b) and b[0] >= x0 - 30 and b[2] <= x1 + 30 and b[1] >= y0 - 14 and b[3] <= y1 + 14 \
                    and not (b[1] >= cy0 - 1 and b[3] <= cy1 + 1):
                x0, y0, x1, y1 = min(x0, b[0]), min(y0, b[1]), max(x1, b[2]), max(y1, b[3])
        return (x0, y0, x1, y1)

    centre = (cx0 + cx1) / 2
    # A wide caption, or a short one centred on the page, belongs to a full-width figure.
    full = (cx1 - cx0) > width * 0.55 or abs(centre - width / 2) < width * 0.06
    column = (page.rect.x0, page.rect.x1) if full else (
        (page.rect.x0, width / 2) if centre < width / 2 else (width / 2, page.rect.x1))
    found = region(-1, *column) or region(1, *column)
    if found and not full and any(g[0] < width / 2 - 8 < width / 2 + 8 < g[2] and g[3] > found[1] and g[1] < found[3]
                                  for g in graphics):
        # Graphics run across the column gap at the figure's height: a two-column figure.
        found = region(-1, page.rect.x0, page.rect.x1) or region(1, page.rect.x0, page.rect.x1) or found
    if found is None:
        return None
    x0, y0, x1, y1 = found
    if (x1 - x0) < 40 or (y1 - y0) < 30:
        return None
    return (max(page.rect.x0, x0 - PAD), max(page.rect.y0, y0 - PAD),
            min(page.rect.x1, x1 + PAD), min(page.rect.y1, y1 + PAD))


def recrop_figure(pdf: Path, page_number: int, caption: str, out: Path, *, dpi: int = 200) -> Path | None:
    """Render the whole figure from the page to ``out`` (PNG); None when it cannot be located."""
    import pymupdf

    with pymupdf.open(pdf) as document:
        if not 1 <= int(page_number or 0) <= len(document):
            return None
        page = document[int(page_number) - 1]
        box = figure_region(page, caption)
        if box is None:
            return None
        pixmap = page.get_pixmap(clip=pymupdf.Rect(*box), dpi=dpi)
        out.parent.mkdir(parents=True, exist_ok=True)
        pixmap.save(str(out))
    return out


def recrop_result(pdf: Path, page_number: int, caption: str, out: Path) -> dict | None:
    """recrop_figure as the asset fields build_report needs: {image_path, image_hash, width, height}."""
    import hashlib

    import pymupdf

    path = recrop_figure(pdf, page_number, caption, out)
    if path is None:
        return None
    pixmap = pymupdf.Pixmap(str(path))
    return dict(image_path=str(path), image_hash=hashlib.sha256(path.read_bytes()).hexdigest(),
                width=pixmap.width, height=pixmap.height)
