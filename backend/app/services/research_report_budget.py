"""Reserve synthesis inside, never on top of, a research run's existing budget."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ReportAllowance:
    sections: int
    calls: int
    seconds: float


def report_allowance(run):
    budget = run["budget"]
    desired = {"quick": 2, "standard": 4, "deep": 6}.get(run["depth"], 2)
    # Collection still needs scope, plan and at least one coverage call. A
    # section needs write+review; outline+overview+overview-review cost three.
    sections = min(desired, max(0, (int(budget["lead_calls"]) - 6) // 2))
    calls = 2 * sections + 3 if sections else 0
    seconds = min(240.0, max(0, float(budget["seconds"])) * 0.15) if calls else 0.0
    return ReportAllowance(sections, calls, seconds)


def collection_budget(run):
    reserved = report_allowance(run)
    return {**run["budget"], "lead_calls": max(1, run["budget"]["lead_calls"] - reserved.calls),
            "seconds": max(0.001, run["budget"]["seconds"] - reserved.seconds)}


def available_sections(run):
    allowance = report_allowance(run)
    remaining = max(0, run["budget"]["lead_calls"] - run["usage"].get("lead_calls", 0))
    return min(allowance.sections, max(0, (remaining - 3) // 2))
