"""Charts and diagrams in research reports.

A chart is never written by the model as numbers. The section writer only
asks to plot an accepted comparison table ({type, category_column,
value_columns, title, unit}); the values are read from that table's reviewed
cells, so a chart can show nothing the support review did not accept.

A diagram (pipeline, taxonomy, system model) is a small node/edge graph with
cited cards. It is reviewed like a paragraph, as the sentence it implies.

Diagram nodes may carry a pictogram (drone, person, tower, server, ...) from svg_icons, so a
system model reads like a picture of the scene rather than a box chart.

The app draws ```chart blocks and diagrams as ```svg (```mermaid without icons); the PDF embeds
SVG drawn here.
"""
from __future__ import annotations

from html import escape
import json
import math
import re

from app.agents.svg_icons import ICONS, icon_group

CHART_TYPES = {"bar", "line", "scatter"}
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
_ID = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,23}")
_VALUE = re.compile(r"[+−-]?\d+(?:[.,]\d+)?")
MAX_NODES, MAX_EDGES = 12, 16


class VisualContractError(ValueError):
    pass


def _label(value, limit):
    text = " ".join(str(value or "").split())
    if not text or len(text) > limit or re.search(r"[<>`\[\]{}|\\]|https?://", text):
        raise VisualContractError("Unsafe or empty visual label")
    return text


# --- charts ---------------------------------------------------------------------

def parse_chart(raw, columns):
    """The writer's request to plot one of its tables; None when absent."""
    if raw in (None, {}):
        return None
    if not isinstance(raw, dict) or raw.get("type") not in CHART_TYPES:
        raise VisualContractError("Malformed chart request")
    category, values = raw.get("category_column"), raw.get("value_columns")
    count = len(columns)
    if (not isinstance(category, int) or not 0 <= category < count or not isinstance(values, list) or not values
            or len(values) > 4 or len(set(values)) != len(values)
            or any(not isinstance(v, int) or not 0 <= v < count or v == category for v in values)):
        raise VisualContractError("Chart columns out of range")
    if raw["type"] == "scatter" and len(values) != 2:
        raise VisualContractError("A scatter plot takes an x and a y column")
    title = _label(raw.get("title") or columns[values[0]], 120)
    unit = _label(raw["unit"], 16) if raw.get("unit") else None
    # A title or unit carries no figures of its own: every number comes from reviewed cells.
    if re.search(r"\d", title.replace(columns[values[0]], "")) or (unit and re.search(r"\d", unit)):
        raise VisualContractError("Chart title or unit adds numbers")
    return dict(type=raw["type"], category=category, values=values, title=title, unit=unit)


def cell_value(cell):
    """The one measured number in a reviewed cell ("75.3%", "0.84 ± 0.02", "$12.4$ dB"); None otherwise."""
    text = str(cell).replace("$", "").replace("−", "-").strip()
    numbers = _VALUE.findall(text)
    if not numbers:
        return None
    if len(numbers) > 1 and not re.search(r"±|\+/-|\\pm", text):
        return None
    try:
        return float(numbers[0].replace(",", "."))
    except ValueError:
        return None


def chart_spec(table, chart):
    """The frontend's ```chart spec from a table's accepted rows; None with too few values."""
    columns, rows = table["columns"], table["rows"]
    if chart["type"] == "scatter":
        points = []
        for row in rows:
            x, y = cell_value(row["cells"][chart["values"][0]]), cell_value(row["cells"][chart["values"][1]])
            if x is not None and y is not None:
                points.append({"x": x, "y": y, "label": " ".join(str(row["cells"][chart["category"]]).split())[:40]})
        if len(points) < 2:
            return None
        return {"type": "scatter", "title": chart["title"], "x": {"label": columns[chart["values"][0]]},
                "y": {"label": columns[chart["values"][1]], **({"unit": chart["unit"]} if chart["unit"] else {})},
                "series": [{"name": chart["title"], "data": points}]}
    categories = [" ".join(str(row["cells"][chart["category"]]).split())[:40] for row in rows]
    series = []
    for column in chart["values"]:
        data = [cell_value(row["cells"][column]) for row in rows]
        if sum(value is not None for value in data) >= 2:
            series.append({"name": columns[column], "data": data})
    if not series or len(set(categories)) != len(categories):
        return None
    return {"type": chart["type"], "title": chart["title"], "x": {"label": columns[chart["category"]], "categories": categories},
            "y": {"label": columns[chart["values"][0]] if len(series) == 1 else "", **({"unit": chart["unit"]} if chart["unit"] else {})},
            "series": series}


def _ticks(low, high, count=5):
    if low == high:
        low, high = low - 1, high + 1
    raw = (high - low) / count
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)
    start = math.floor(low / step) * step
    ticks = []
    value = start
    while value <= high + step * 1e-9 and len(ticks) < 30:
        ticks.append(round(value, 10))
        value += step
    if ticks[-1] < high:
        ticks.append(round(ticks[-1] + step, 10))
    return ticks


def _fmt(value):
    return f"{value:g}"


def chart_svg(spec, font="Libertinus Serif"):
    """A static SVG of a chart spec for the PDF (same look as the app's chart)."""
    width, height = 640, 360
    left, right, top, bottom = 62, 20, 16, 70 if len(spec["series"]) > 1 else 56
    plot_w, plot_h = width - left - right, height - top - bottom
    series = spec["series"]
    values = [v for s in series for v in ((p["y"] for p in s["data"]) if spec["type"] == "scatter" else s["data"]) if v is not None]
    low = min(values + ([0] if spec["type"] == "bar" else []))
    high = max(values + ([0] if spec["type"] == "bar" else []))
    yt = _ticks(low, high)
    y0, y1 = yt[0], yt[-1]

    def ys(v):
        return top + plot_h - (v - y0) / ((y1 - y0) or 1) * plot_h

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
           f'font-family="{font}" font-size="12">', f'<rect width="{width}" height="{height}" fill="#ffffff"/>']
    for t in yt:
        out.append(f'<line x1="{left}" x2="{width - right}" y1="{ys(t):.1f}" y2="{ys(t):.1f}" stroke="#ececea"/>')
        out.append(f'<text x="{left - 8}" y="{ys(t) + 4:.1f}" text-anchor="end" fill="#8a8a86">{_fmt(t)}</text>')
    if spec["type"] == "scatter":
        xs = [p["x"] for p in series[0]["data"]]
        xt = _ticks(min(xs), max(xs))

        def xs_(v):
            return left + (v - xt[0]) / ((xt[-1] - xt[0]) or 1) * plot_w

        for t in xt:
            out.append(f'<text x="{xs_(t):.1f}" y="{top + plot_h + 18}" text-anchor="middle" fill="#8a8a86">{_fmt(t)}</text>')
        for p in series[0]["data"]:
            cx, cy = xs_(p["x"]), ys(p["y"])
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5.5" fill="{SERIES[0]}" stroke="#fff" stroke-width="2"/>')
            out.append(f'<text x="{cx + 8:.1f}" y="{cy - 7:.1f}" fill="#1c1c1a">{escape(p["label"])}</text>')
    else:
        categories = spec["x"]["categories"]
        band = plot_w / max(len(categories), 1)
        base = ys(max(y0, min(0, y1)))
        for i, category in enumerate(categories):
            cx = left + band * (i + 0.5)
            label = category if len(category) <= 16 else category[:15] + "…"
            out.append(f'<text x="{cx:.1f}" y="{top + plot_h + 18}" text-anchor="middle" fill="#5c5c58">{escape(label)}</text>')
        if spec["type"] == "bar":
            inner = min(band * 0.72, len(series) * 44)
            bar = max(inner / len(series) - 2, 2)
            for s, item in enumerate(series):
                for i, value in enumerate(item["data"]):
                    if value is None:
                        continue
                    x = left + band * (i + 0.5) - inner / 2 + s * (bar + 2)
                    y, h = min(ys(value), base), max(abs(ys(value) - base), 1)
                    out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar:.1f}" height="{h:.1f}" rx="2" fill="{SERIES[s]}"/>')
                    if len(series) * len(categories) <= 16:
                        out.append(f'<text x="{x + bar / 2:.1f}" y="{y - 4:.1f}" text-anchor="middle" font-size="10.5" fill="#1c1c1a">{_fmt(value)}</text>')
        else:
            for s, item in enumerate(series):
                points = [(left + band * (i + 0.5), ys(v)) for i, v in enumerate(item["data"]) if v is not None]
                out.append('<polyline fill="none" stroke-width="2" stroke="' + SERIES[s] + '" points="'
                           + " ".join(f"{x:.1f},{y:.1f}" for x, y in points) + '"/>')
                out += [f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{SERIES[s]}" stroke="#fff" stroke-width="2"/>' for x, y in points]
        out.append(f'<line x1="{left}" x2="{width - right}" y1="{base:.1f}" y2="{base:.1f}" stroke="#c9c9c5"/>')
    if spec["x"].get("label"):
        out.append(f'<text x="{left + plot_w / 2:.1f}" y="{top + plot_h + 38}" text-anchor="middle" fill="#5c5c58">{escape(spec["x"]["label"])}</text>')
    unit = spec["y"].get("unit")
    ylabel = (spec["y"].get("label") or "") + (f" ({unit})" if unit and unit not in (spec["y"].get("label") or "") else "")
    if ylabel.strip():
        out.append(f'<text transform="translate(16 {top + plot_h / 2:.1f}) rotate(-90)" text-anchor="middle" fill="#5c5c58">{escape(ylabel.strip())}</text>')
    if len(series) > 1:
        x = left
        for s, item in enumerate(series):
            out.append(f'<circle cx="{x + 5}" cy="{height - 12}" r="5" fill="{SERIES[s]}"/>')
            out.append(f'<text x="{x + 14}" y="{height - 8}" fill="#5c5c58">{escape(item["name"])}</text>')
            x += 24 + 7 * len(item["name"])
    out.append("</svg>")
    return "\n".join(out)


# --- diagrams -------------------------------------------------------------------

def parse_diagram(raw):
    """A node/edge graph from the writer; None when absent."""
    if raw in (None, {}):
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("nodes"), list) or not isinstance(raw.get("edges"), list):
        raise VisualContractError("Malformed diagram")
    if not 2 <= len(raw["nodes"]) <= MAX_NODES or not 1 <= len(raw["edges"]) <= MAX_EDGES:
        raise VisualContractError("Diagram size out of bounds")
    nodes, icons = {}, {}
    for node in raw["nodes"]:
        if not isinstance(node, dict) or not isinstance(node.get("id"), str) or not _ID.fullmatch(node["id"]) or node["id"] in nodes:
            raise VisualContractError("Bad diagram node id")
        nodes[node["id"]] = _label(node.get("label"), 60)
        if node.get("icon") in ICONS:
            icons[node["id"]] = node["icon"]
    edges = []
    for edge in raw["edges"]:
        if not isinstance(edge, dict) or edge.get("from") not in nodes or edge.get("to") not in nodes or edge["from"] == edge["to"]:
            raise VisualContractError("Bad diagram edge")
        edges.append(dict(source=edge["from"], target=edge["to"],
                          label=_label(edge["label"], 40) if edge.get("label") else ""))
    title = _label(raw.get("title") or "", 120)
    diagram = dict(title=title, nodes=nodes, edges=edges)
    if icons:
        diagram["icons"] = icons            # pictograms only; the reviewed claim is the labels and edges
    return diagram


def diagram_text(diagram):
    """The claim the diagram makes, for the support review."""
    parts = [f"{diagram['nodes'][e['source']]} → {diagram['nodes'][e['target']]}" + (f" ({e['label']})" if e["label"] else "")
             for e in diagram["edges"]]
    return f"{diagram['title']}: " + "; ".join(parts) + "."


def diagram_mermaid(diagram):
    def quote(text):
        return '"' + text.replace('"', "'") + '"'

    lines = ["flowchart " + ("TD" if len(diagram["nodes"]) > 4 else "LR")]
    lines += [f"  {node}[{quote(label)}]" for node, label in diagram["nodes"].items()]
    lines += [f"  {e['source']} -->" + (f"|{quote(e['label'])}|" if e["label"] else "") + f" {e['target']}"
              for e in diagram["edges"]]
    return "\n".join(lines)


def _layers(diagram):
    """Longest-path layering over the graph without its back edges (cycles stay drawable)."""
    nodes = list(diagram["nodes"])
    children = {node: [] for node in nodes}
    for edge in diagram["edges"]:
        children[edge["source"]].append(edge["target"])
    state, forward = {}, []

    def visit(node):
        state[node] = "open"
        for child in children[node]:
            if state.get(child) == "open":
                continue                      # back edge: ignored for layering
            forward.append((node, child))
            if child not in state:
                visit(child)
        state[node] = "done"

    for node in nodes:
        if node not in state:
            visit(node)
    layer = {node: 0 for node in nodes}
    for _ in nodes:
        for source, target in forward:
            layer[target] = max(layer[target], layer[source] + 1)
    return layer


def _wrap(text, width=20):
    words, lines, line = text.split(), [], ""
    for word in words:
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return (lines + [line])[:3]


# Light fills by layer, so the reading order (top to bottom) is visible at a glance.
TINTS = (("#eef3fb", "#7d9cc7"), ("#eaf6ef", "#6fae86"), ("#fdf2e4", "#d49a5a"), ("#f2eefb", "#9a86d6"))


def diagram_svg(diagram, font="Libertinus Serif"):
    layer = _layers(diagram)
    rows = {}
    for node in diagram["nodes"]:
        rows.setdefault(layer[node], []).append(node)
    icons = diagram.get("icons") or {}
    box_w, box_h, gap_x, gap_y = 150, (96 if icons else 54), 40, 58
    widest = max(len(r) for r in rows.values())
    inner_w = widest * box_w + (widest - 1) * gap_x
    position = {}

    def place(depth, nodes):
        row_w = len(nodes) * box_w + (len(nodes) - 1) * gap_x
        for i, node in enumerate(nodes):
            position[node] = ((inner_w - row_w) / 2 + i * (box_w + gap_x), depth * (box_h + gap_y))

    for depth, nodes in sorted(rows.items()):
        place(depth, nodes)
    # Fewer crossings: each row is ordered by where its neighbours in the row above sit (barycentre).
    neighbours = {node: [] for node in diagram["nodes"]}
    for e in diagram["edges"]:
        neighbours[e["source"]].append(e["target"])
        neighbours[e["target"]].append(e["source"])
    for depth, nodes in sorted(rows.items())[1:]:
        def centre(node):
            above = [position[n][0] for n in neighbours[node] if layer[n] < depth]
            return sum(above) / len(above) if above else position[node][0]
        rows[depth] = sorted(nodes, key=lambda node: (centre(node), nodes.index(node)))
        place(depth, rows[depth])
    pairs = {(e["source"], e["target"]) for e in diagram["edges"]}
    edges, labels = [], []
    # Bounding box of everything drawn; the viewBox is fitted to it at the end.
    box = [0.0, 0.0, inner_w, len(rows) * box_h + (len(rows) - 1) * gap_y]

    def grow(x0, y0, x1, y1):
        box[0], box[1], box[2], box[3] = min(box[0], x0), min(box[1], y0), max(box[2], x1), max(box[3], y1)

    # Edges between rows leave and enter a box at spread-out points, ordered by the far end's position.
    downward = [e for e in diagram["edges"] if layer[e["target"]] - layer[e["source"]] == 1
                and (e["target"], e["source"]) not in pairs]

    def port(edge, end):
        mine, other = ("source", "target") if end == "out" else ("target", "source")
        siblings = sorted((x for x in downward if x[mine] == edge[mine]), key=lambda x: position[x[other]][0])
        if len(siblings) < 2:
            return 0.0
        spread = min(box_w * 0.5, 28 * (len(siblings) - 1))
        return -spread / 2 + spread * siblings.index(edge) / (len(siblings) - 1)

    # Labels avoid each other and the boxes: tried at several points along their curve.
    taken = [(x, y, box_w, box_h) for x, y in position.values()]

    def free(left, top, width, height):
        return not any(left < x + w + 2 and x < left + width + 2 and top < y + h + 2 and y < top + height + 2
                       for x, y, w, h in taken)

    for index, e in enumerate(diagram["edges"]):
        (sx, sy), (tx, ty) = position[e["source"]], position[e["target"]]
        curve = None
        side = 0                              # -1 / +1: the label sits outside a curve on that side
        if (e["target"], e["source"]) in pairs and abs(layer[e["target"]] - layer[e["source"]]) == 1:
            # A two-way pair between adjacent rows (state ↓, action ↑): two parallel arrows, labels outside.
            down = ty > sy
            shift = -16 if down else 16
            x1, x2 = sx + box_w / 2 + shift, tx + box_w / 2 + shift
            y1, y2 = (sy + box_h, ty) if down else (sy, ty + box_h)
            middle = (y1 + y2) / 2
            path = f"M{x1:.1f},{y1:.1f} C{x1:.1f},{middle:.1f} {x2:.1f},{middle:.1f} {x2:.1f},{y2:.1f}"
            lx, ly, side = (x1 + x2) / 2, middle, (-1 if down else 1)
            curve = (x1, y1, x1, middle, x2, middle, x2, y2)
        elif ty > sy and layer[e["target"]] - layer[e["source"]] > 1:
            # Skips a layer: around the left side, so it never crosses the boxes in between.
            bulge = 34 + 12 * (index % 3)
            x1, y1, x2, y2 = sx, sy + box_h / 2, tx, ty + box_h / 2
            path = f"M{x1:.1f},{y1:.1f} C{x1 - bulge:.1f},{y1:.1f} {x2 - bulge:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
            lx, ly, side = min(x1, x2) - bulge * 0.75, (y1 + y2) / 2, -1
            grow(min(x1, x2) - bulge - 4, min(y1, y2), max(x1, x2), max(y1, y2))
        elif ty > sy:
            x1, y1, x2, y2 = sx + box_w / 2 + port(e, "out"), sy + box_h, tx + box_w / 2 + port(e, "in"), ty
            middle = (y1 + y2) / 2
            path = f"M{x1:.1f},{y1:.1f} C{x1:.1f},{middle:.1f} {x2:.1f},{middle:.1f} {x2:.1f},{y2:.1f}"
            lx, ly = (x1 + x2) / 2, middle
            curve = (x1, y1, x1, middle, x2, middle, x2, y2)
        elif ty < sy:
            # Back edge: around the right side, so it never overlaps the forward chain.
            bulge = 34 + 12 * (index % 3)
            x1, y1, x2, y2 = sx + box_w, sy + box_h / 2, tx + box_w, ty + box_h / 2
            path = f"M{x1:.1f},{y1:.1f} C{x1 + bulge:.1f},{y1:.1f} {x2 + bulge:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
            lx, ly, side = max(x1, x2) + bulge * 0.75, (y1 + y2) / 2, 1
            grow(x1, min(y1, y2), max(x1, x2) + bulge, max(y1, y2))
        else:
            x1, y1 = (sx + box_w, sy + box_h / 2) if tx > sx else (sx, sy + box_h / 2)
            x2, y2 = (tx, ty + box_h / 2) if tx > sx else (tx + box_w, ty + box_h / 2)
            path, lx, ly = f"M{x1:.1f},{y1:.1f} L{x2:.1f},{y2:.1f}", (x1 + x2) / 2, y1 - 12
        edges.append(f'<path d="{path}" fill="none" stroke="#7b8794" stroke-width="1.4" marker-end="url(#arrow)"/>')
        if e["label"]:
            lines = _wrap(e["label"], 18)[:2]
            width = max(len(line) for line in lines) * 5.4 + 8
            height = len(lines) * 12 + 4
            if curve:
                x1, y1, c1x, c1y, c2x, c2y, x2, y2 = curve
                spots = [((1 - t) ** 3 * x1 + 3 * (1 - t) ** 2 * t * c1x + 3 * (1 - t) * t * t * c2x + t ** 3 * x2,
                          (1 - t) ** 3 * y1 + 3 * (1 - t) ** 2 * t * c1y + 3 * (1 - t) * t * t * c2y + t ** 3 * y2)
                         for t in (0.5, 0.35, 0.65, 0.22, 0.78)]
            else:
                spots = [(lx, ly), (lx, ly - 16), (lx, ly + 16)]
            spots = [(x + side * (width / 2 + 2), y) for x, y in spots]
            lx, ly = next(((x, y) for x, y in spots if free(x - width / 2, y - height / 2, width, height)), spots[0])
            left, top = lx - width / 2, ly - height / 2
            taken.append((left, top, width, height))
            grow(left, top, left + width, top + height)
            labels.append(f'<rect x="{left:.1f}" y="{top:.1f}" width="{width:.1f}" height="{height:.1f}" rx="3" fill="#ffffff" fill-opacity="0.92"/>')
            labels += [f'<text x="{lx:.1f}" y="{top + 12 + i * 12:.1f}" text-anchor="middle" font-size="10" fill="#5c5c58">{escape(line)}</text>'
                       for i, line in enumerate(lines)]
    nodes = []
    for node, label in diagram["nodes"].items():
        x, y = position[node]
        fill, line_colour = TINTS[layer[node] % len(TINTS)]
        nodes.append(f'<rect x="{x + 1.5:.1f}" y="{y + 2.5:.1f}" width="{box_w}" height="{box_h}" rx="10" fill="#1c2a3a" fill-opacity="0.07"/>')
        nodes.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{box_w}" height="{box_h}" rx="10" fill="{fill}" stroke="{line_colour}" stroke-width="1.2"/>')
        if node in icons:
            nodes.append(icon_group(icons[node], x + box_w / 2 - 20, y + 7, 40))
            lines = _wrap(label)[:2]
            start = y + 62 + (12 if len(lines) == 1 else 5)
        else:
            lines = _wrap(label)
            start = y + box_h / 2 - (len(lines) - 1) * 7 + 4
        nodes += [f'<text x="{x + box_w / 2:.1f}" y="{start + i * 14:.1f}" text-anchor="middle" fill="#1c1c1a">{escape(line)}</text>'
                  for i, line in enumerate(lines)]
    pad = 16
    x0, y0, width, height = box[0] - pad, box[1] - pad, box[2] - box[0] + 2 * pad, box[3] - box[1] + 2 * pad
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:.0f} {y0:.0f} {width:.0f} {height:.0f}" width="{width:.0f}" '
           f'height="{height:.0f}" font-family="{font}" font-size="12">',
           f'<rect x="{x0:.0f}" y="{y0:.0f}" width="{width:.0f}" height="{height:.0f}" fill="#ffffff"/>',
           '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
           '<path d="M0 0 L10 5 L0 10 z" fill="#7b8794"/></marker></defs>']
    return "\n".join(out + edges + nodes + labels + ["</svg>"])


def fenced(kind, body):
    """A fenced block whose body can never close the fence early."""
    text = json.dumps(body, ensure_ascii=False) if kind == "chart" else body
    return f"```{kind}\n{text.replace('```', '')}\n```"
