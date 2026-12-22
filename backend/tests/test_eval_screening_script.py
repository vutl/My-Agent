"""The screening eval runner with a stub client: no network, no data, temp files only."""
import asyncio
from datetime import date
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

from app.career.derived import derived_facts
from app.career.draft_guard import screening_table
from app.career.profile import save_profile
from tests.test_career import make_profile

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "eval_screening_answers.py"
spec = importlib.util.spec_from_file_location("eval_screening_answers", SCRIPT)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
TODAY = date(2026, 12, 22)


class Stub:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(message=json.dumps(self.replies.pop(0)))


def item():
    first = dict(ref="pub", question="Have you published research?", options=["Yes", "No"])
    second = dict(ref="why", question="Tell us about a project", kind="text", input="textarea", options=[],
                  helper="0/1000")
    return dict(id="x1", category="A", url="https://jobs.example/apply", job=dict(posting_id="p", title="T", company="C"),
                passes=[[first], [second]],
                expected=dict(pub=dict(behaviour="apply", answer=["Yes"]), why=dict(behaviour="apply", must_not=["Kubernetes"])))


def test_runner_two_passes_answered_rows_and_deterministic_judge(tmp_path):
    profile = make_profile()
    save_profile(tmp_path, profile)
    replies = [dict(answers=[dict(ref="pub", answer=["Yes"], evidence=["pub-1"], confidence="confident")]),
               dict(answers=[dict(ref="why", confidence="confident", sentences=[
                   dict(text="I curated a 30-hour speech corpus with annotation guidelines.", evidence=["a-2"])])])]
    client = Stub(replies)
    run = asyncio.run(runner.run_item(item(), profile=profile, client=client, today=TODAY, answers_path=None,
                                      profile_path=tmp_path / "career" / "profile.json"))
    assert run["calls_per_fill"] == 2 and len(run["pass_seconds"]) == 2
    second_prompt = json.loads(client.calls[1]["messages"][1]["content"])
    assert second_prompt["answered"] == [dict(question="Have you published research?", section="", answer=["Yes"])]
    table = screening_table(profile, derived_facts(profile, today=TODAY), {}, [])
    verdicts = runner.judge_item(item(), run, table=table)
    assert [(v["ref"], v["got"], v["issues"]) for v in verdicts] == [("pub", "apply", []), ("why", "apply", [])]
    summary = runner.summarize(verdicts, [run])
    assert summary["auto_applied_guesses"] == 2 and summary["wrong_among_auto_applied"] == 0
    assert summary["calls_per_fill"] == 2 and summary["needs_you_share"] == {"A": 0.0}
    packets = runner.draft_packets([item()], [run], table)
    assert packets[0]["id"] == "x1:why" and packets[0]["evidence"][0]["id"] == "a-2"


def test_helpers():
    old = runner.strip_new_fields(dict(ref="q", question="Q", kind="text", input="textarea", options=[], helper="h",
                                       placeholder="p", max_length=5, required=True))
    assert old == dict(ref="q", question="Q", kind="text", input="text", options=[])
    assert runner.wilson(0, 0) == (0.0, 0.0)
    low, high = runner.wilson(1, 20)
    assert 0 < low < 0.05 < high < 0.3
