"""Persisted report reservation, inside the original research call/wall budget."""
from dataclasses import asdict, dataclass, field
import math


POLICY_VERSION = "research-report-budget-v2-visuals"
PUBLICATION_SECONDS = 30.0


@dataclass
class ReportAllowance:
    primary_capacity: int
    comparison_capacity: int
    outline_mode: str
    overview_mode: str
    calls: int
    seconds: float
    concurrency: int = 2
    policy_version: str = POLICY_VERSION
    consumed_calls: int = 0
    consumed_seconds: float = 0.0
    admitted_question_ids: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    frozen: bool = False
    model_policy: dict = field(default_factory=dict)
    # One write/review pair that adds comparison tables, charts and diagrams to the accepted report.
    visuals: bool = False

    @property
    def sections(self):
        return self.primary_capacity + self.comparison_capacity

    @property
    def model_calls(self):
        return int(self.outline_mode == "model") + 2 * int(self.overview_mode == "model") + 2 * int(self.visuals)

    def required_seconds(self):
        return PUBLICATION_SECONDS + 75 * (self.model_calls + 2 * math.ceil(self.sections / self.concurrency))


def report_allowance(run, *, concurrency=2):
    saved = run.get("brief", {}).get("report_allowance")
    if saved and saved.get("policy_version") == POLICY_VERSION:
        return ReportAllowance(**saved)
    budget, used = run["budget"], run.get("usage", {})
    primary, comparison, outline, overview = {
        "quick": (4, 0, "deterministic", "extract"),
        # A model-written overview: an extracted one repeats section paragraphs verbatim.
        "standard": (8, 0, "model", "model"),
        "deep": (12, 2, "model", "model"),
    }[run["depth"]]
    allowance = ReportAllowance(primary, comparison, outline, overview, 0, 0,
                                concurrency=max(1, min(2, concurrency)), visuals=run["depth"] != "quick")
    remaining_calls = max(0, budget["lead_calls"] - used.get("lead_calls", 0))
    remaining_time = max(0.0, budget["seconds"] - used.get("seconds", 0))

    def fits():
        return (2 * allowance.sections + allowance.model_calls <= remaining_calls
                and allowance.required_seconds() <= remaining_time)

    # Primary write/review pairs always outrank optional work.
    while not fits() and allowance.comparison_capacity:
        allowance.comparison_capacity -= 1
    if not fits() and allowance.visuals:
        allowance.visuals = False
        allowance.limitations.append("no_visuals")
    if not fits():
        allowance.overview_mode = "extract"
    if not fits():
        allowance.outline_mode = "deterministic"
    while not fits() and allowance.primary_capacity:
        allowance.primary_capacity -= 1
    if allowance.primary_capacity < primary:
        allowance.limitations.append("reduced_primary_capacity")
    allowance.calls = 2 * allowance.sections + allowance.model_calls
    allowance.seconds = min(remaining_time, allowance.required_seconds())
    return allowance


def persist_allowance(store, task_id, allowance):
    brief = store.get(task_id)["brief"]
    brief["report_allowance"] = asdict(allowance)
    store.update(task_id, brief=brief)


def collection_budget(run):
    reserved = report_allowance(run)
    return {**run["budget"], "lead_calls": max(0, run["budget"]["lead_calls"] - reserved.calls),
            "seconds": max(0, run["budget"]["seconds"] - reserved.seconds)}


def collection_ratio(run):
    """Lead exhaustion stops lead operations, not independently funded workers."""
    budget = collection_budget(run)
    return max((run["usage"].get(key, 0) / budget[key] if budget[key] > 0 else 1.0)
               for key in ("worker_calls", "pages", "seconds"))


def available_sections(run):
    # Capacity is stable on resume, including when every model result is cached.
    return report_allowance(run).sections
