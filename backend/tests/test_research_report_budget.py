from dataclasses import asdict

import pytest

from app.services.research import DEPTHS
from app.services.research_report_budget import available_sections, collection_budget, collection_ratio, report_allowance


@pytest.mark.parametrize("depth,primary,comparisons,calls,seconds", [
    ("quick", 4, 0, 8, 330), ("standard", 8, 0, 21, 1005), ("deep", 12, 2, 33, 1455)])
def test_reservation_is_inside_original_budget(depth, primary, comparisons, calls, seconds):
    run = dict(depth=depth, budget=DEPTHS[depth], usage=dict(lead_calls=2), brief={})
    allowance = report_allowance(run)
    assert allowance.overview_mode == ("extract" if depth == "quick" else "model")
    assert (allowance.primary_capacity, allowance.comparison_capacity, allowance.calls, allowance.seconds) == (
        primary, comparisons, calls, seconds)
    run["brief"]["report_allowance"] = asdict(allowance)
    collection = collection_budget(run)
    assert collection["lead_calls"] + calls == run["budget"]["lead_calls"]
    assert collection["seconds"] + seconds == run["budget"]["seconds"]
    assert collection["worker_calls"] == run["budget"]["worker_calls"]
    run["usage"]["lead_calls"] = run["budget"]["lead_calls"]
    assert available_sections(run) == primary + comparisons  # cached work still assembles
    assert report_allowance(run) == allowance


def test_spent_custom_budget_reduces_optional_work_before_primary_pairs():
    run = dict(depth="deep", budget=DEPTHS["deep"], usage=dict(lead_calls=16))
    allowance = report_allowance(run)
    assert allowance.primary_capacity == 12 and allowance.comparison_capacity == 0
    assert allowance.outline_mode == "deterministic" and allowance.overview_mode == "extract"
    assert allowance.calls == 24
    run["usage"]["lead_calls"] = 39
    assert report_allowance(run).calls == 0


@pytest.mark.parametrize("seconds,concurrency", [(3600, 1), (180, 2), (0, 2)])
def test_time_reservation_is_clamped_and_concurrency_aware(seconds, concurrency):
    run = dict(depth="deep", budget={**DEPTHS["deep"], "seconds": seconds}, usage={})
    allowance = report_allowance(run, concurrency=concurrency)
    assert 0 <= allowance.seconds <= seconds
    assert allowance.calls <= 40
    if seconds == 3600:
        assert allowance.seconds == 2505
    elif seconds == 0:
        assert allowance.calls == 0 and collection_ratio(run) == 1


def test_tiny_custom_budget_accounts_for_planning_and_zero_lead_limit():
    run = dict(depth="quick", budget={**DEPTHS["quick"], "lead_calls": 2}, usage=dict(lead_calls=2))
    assert report_allowance(run).calls == 0 and available_sections(run) == 0
    assert collection_budget(run)["lead_calls"] == 2
    run["budget"]["lead_calls"] = 10
    run["brief"] = dict(report_allowance=asdict(report_allowance(run)))
    run["usage"]["lead_calls"] = 2
    assert collection_budget(run)["lead_calls"] == 2
    assert collection_ratio(run) == 0  # workers remain independently funded
