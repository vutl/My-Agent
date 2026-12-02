"""Audit a finished research run against fixed criteria, so a change is judged on several questions
rather than by reading one report.

    backend/.venv/bin/python scripts/research_audit.py <task_id> [<task_id> ...] [--db data/sqlite/app.db]

Each check prints PASS / WARN / FAIL with the numbers behind it. The criteria are the pipeline's own
promises, independent of any topic:

- collection: every subquestion judged by the evaluator (reflect); a second round ran when the depth
  has one; the coverage review could add expansions;
- breadth: sources read and cited, share of peer-reviewed/official sources;
- answers: subquestions without reviewed evidence (unanswered) vs answered on thin collection;
- figures: chosen paper figures were vision-checked complete; their captions are short and end
  where the figure's caption ends (no run-on body text);
- report: formulas and drawn visuals present (informational), PDF available.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sqlite3

ROOT = Path(__file__).resolve().parents[1]


def connect(path):
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def audit(connection, task_id):
    run = connection.execute("SELECT * FROM research_runs WHERE task_id=?", (task_id,)).fetchone()
    if run is None:
        return [("FAIL", "run", "not found")]
    budget, usage = json.loads(run["budget_json"]), json.loads(run["usage_json"])
    questions = connection.execute("SELECT * FROM research_subquestions WHERE task_id=? ORDER BY idx", (task_id,)).fetchall()
    answer = connection.execute(
        "SELECT payload_json FROM task_events WHERE task_id=? AND kind='answer' AND json_extract(payload_json,'$.text') IS NOT NULL "
        "ORDER BY seq DESC LIMIT 1", (task_id,)).fetchone()
    payload = json.loads(answer["payload_json"]) if answer else {}
    coverage = (payload.get("verification") or {}).get("coverage") or {}
    text = payload.get("text") or ""
    rows = []

    def row(level, name, detail):
        rows.append((level, name, detail))

    # Collection: the evaluator saw every subquestion; later rounds and expansions happened.
    judged = [q for q in questions if any(k.startswith("reflect_") for k in json.loads(q["state_json"] or "{}"))]
    origins = {}
    for q in questions:
        origins[q["origin"]] = origins.get(q["origin"], 0) + 1
    researched = [q for q in questions if q["status"] != "pending"]
    row("PASS" if len(judged) == len(researched) else "FAIL", "evaluator saw every subquestion",
        f"{len(judged)}/{len(researched)} researched subquestions judged by reflect")
    rounds = budget.get("rounds", 1)
    row("PASS" if run["round"] >= min(2, rounds) else "FAIL", "later round ran",
        f"round {run['round']} of {rounds}; stop: {run['stop_reason']}")
    row("PASS" if rounds == 1 or origins.get("expansion", 0) + origins.get("conflict", 0) > 0 else "WARN",
        "coverage review added questions", f"origins {origins}")
    row("INFO", "usage", f"worker {usage.get('worker_calls')}/{budget.get('worker_calls')}, pages {usage.get('pages')}/"
                         f"{budget.get('pages')}, {round(usage.get('seconds', 0) / 60)} min")

    # Breadth and quality of sources.
    read = connection.execute("SELECT COUNT(*) FROM research_sources WHERE task_id=? AND status='read'", (task_id,)).fetchone()[0]
    cited = re.search(r"Nguồn được trích: (\d+) — ([^\n]+)|Cited sources: (\d+) — ([^\n]+)", text)
    cited_n = int(cited.group(1) or cited.group(3)) if cited else 0
    tiers = (cited.group(2) or cited.group(4)) if cited else ""
    reviewed = sum(int(n) for n in re.findall(r"(\d+) (?:bài báo có bình duyệt|tài liệu chính thức|peer-reviewed paper|official document)", tiers))
    row("PASS" if cited_n >= 20 else "WARN", "sources", f"{read} read, {cited_n} cited: {tiers}")
    row("PASS" if cited_n and reviewed / cited_n >= 0.5 else "WARN", "peer-reviewed/official share",
        f"{reviewed}/{cited_n}" if cited_n else "no cited sources")

    # Answers.
    states = coverage.get("questions", {})
    unanswered = [q["text"][:70] for q in questions if states.get(q["id"]) not in (None, "reviewed")]
    thin = [q["text"][:70] for q in questions if states.get(q["id"]) == "reviewed" and q["status"] != "covered"]
    row("PASS" if not unanswered else "WARN", "unanswered subquestions", f"{len(unanswered)}: {unanswered}")
    row("INFO", "answered on thin collection", f"{len(thin)} of {len(states)}")

    # Figures.
    selected = coverage.get("figures_selected") or []
    checks = coverage.get("figure_checks") or {}
    shown = re.findall(r"!\[([^\]]*)\]", text)
    long_captions = [c for c in shown if len(c) > 220]
    row("INFO", "paper figures", f"offered {len(coverage.get('figures_offered') or [])}, selected {len(selected)}, "
                                 f"shown {len(shown)}, re-cropped {sum(1 for v in checks.values() if v.get('recropped'))}")
    retained = set(payload.get("retained_asset_ids") or [])
    cut_shown = [k for k, v in checks.items() if v.get("complete") is False and k in retained]
    row("PASS" if not cut_shown else "FAIL", "no cut-off figure shown",
        f"{sum(1 for v in checks.values() if v.get('complete'))}/{len(checks)} checked complete; "
        f"{sum(1 for v in checks.values() if v.get('complete') is False)} left out; {len(cut_shown)} cut-off shown")
    row("PASS" if not long_captions else "FAIL", "captions end where the figure's caption ends",
        f"{len(long_captions)} over 220 chars" + (f": {long_captions[0][:120]}…" if long_captions else ""))
    trimmed = coverage.get("figure_captions") or {}
    row("PASS" if all(k in trimmed for k in selected) else "WARN", "captions trimmed by the visuals step",
        f"{sum(1 for k in selected if k in trimmed)}/{len(selected)} chosen figures")

    # Report.
    row("INFO", "formulas / drawn visuals", f"{text.count('$$') // 2} display formulas, "
                                            f"{text.count('```svg') + text.count('```mermaid')} diagrams, {text.count('```chart')} charts")
    row("PASS" if payload.get("pdf_status") == "available" else "WARN", "PDF", str(payload.get("pdf_status")))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("task_ids", nargs="+")
    parser.add_argument("--db", default=str(ROOT / "data/sqlite/app.db"))
    args = parser.parse_args()
    with connect(args.db) as connection:
        for task_id in args.task_ids:
            question = connection.execute("SELECT question FROM research_runs WHERE task_id=?", (task_id,)).fetchone()
            print(f"\n== {task_id[:8]}  {(question[0] if question else '')[:90]}")
            for level, name, detail in audit(connection, task_id):
                print(f"  {level:<4} {name}: {detail}")


if __name__ == "__main__":
    main()
