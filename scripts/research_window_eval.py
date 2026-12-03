"""Window-ranking regression: does extraction read the window that answers the subquestion?

Usage: backend/.venv/bin/python scripts/research_window_eval.py
Reads the papers from pdf/ (not in git) and evals/research_windows/eval.json. Baseline before
2026-12-03 (Vietnamese word overlap, page order): hit@2 0.30. BM25 + English queries: 0.80.
"""
import json
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.agents.research_runner import page_windows  # noqa: E402

data = json.loads((ROOT / "evals/research_windows/eval.json").read_text())
texts = {}
for name in data["papers"]:
    path = ROOT / "pdf" / name
    texts[name] = "".join(page.get_text() for page in pymupdf.open(path)) if path.is_file() else None
h1 = h2 = n = 0
for item in data["items"]:
    text = texts[data["papers"][item["paper"]]]
    if text is None:
        continue
    got = [index for index, _ in page_windows(text, item["subq"], item["queries"])][:2]
    n += 1
    h1 += got[0] in item["relevant"]
    h2 += bool(set(got) & set(item["relevant"]))
print(f"{n} items  hit@1 {h1 / n:.2f}  hit@2 {h2 / n:.2f}")
