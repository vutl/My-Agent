import pytest

from app.services.research import DEPTHS
from app.services.research_report_budget import available_sections, collection_budget, report_allowance


@pytest.mark.parametrize("depth,sections,calls", [("quick", 2, 7), ("standard", 4, 11), ("deep", 6, 15)])
def test_reservation_is_inside_original_budget(depth, sections, calls):
    run = dict(depth=depth, budget=DEPTHS[depth], usage=dict(lead_calls=0))
    allowance = report_allowance(run)
    assert allowance.sections == sections and allowance.calls == calls
    collection = collection_budget(run)
    assert collection["lead_calls"] + calls == run["budget"]["lead_calls"]
    assert collection["seconds"] + allowance.seconds == run["budget"]["seconds"]
    assert collection["worker_calls"] == run["budget"]["worker_calls"]
    assert available_sections(run) == sections


def test_resume_with_old_budget_exhaustion_cannot_grant_free_calls():
    run = dict(depth="deep", budget=DEPTHS["deep"], usage=dict(lead_calls=39))
    assert available_sections(run) == 0
    run["usage"]["lead_calls"] = 35
    assert available_sections(run) == 1


def test_tiny_custom_budget_does_not_add_allowance():
    run = dict(depth="quick", budget={**DEPTHS["quick"], "lead_calls": 2}, usage={})
    assert report_allowance(run).calls == 0 and available_sections(run) == 0
    assert collection_budget(run)["lead_calls"] == 2
