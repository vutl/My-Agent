"""Durable synthesis checkpoints, independent of disposable PDF scratch files."""
import json
from datetime import UTC, datetime
import time
import uuid

from app.db.sqlite import connect
from app.llm.scheduler import ResearchHalted


STATE_VERSION = "research-report-state-v2"


class ReportCheckpoint:
    def __init__(self, db_path, task_id, policy_fingerprint):
        self.db_path, self.task_id, self.policy = db_path, task_id, STATE_VERSION + ":" + policy_fingerprint
        with connect(db_path) as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS research_report_steps ("
                "task_id TEXT NOT NULL REFERENCES research_runs(task_id) ON DELETE CASCADE,"
                "policy TEXT NOT NULL, step_key TEXT NOT NULL, result_json TEXT NOT NULL,"
                "PRIMARY KEY(task_id,policy,step_key))")

    def get(self, key):
        return self.lookup(key)[1]

    def lookup(self, key):
        with connect(self.db_path) as connection:
            row = connection.execute("SELECT result_json FROM research_report_steps WHERE task_id=? AND policy=? AND step_key=?",
                                     (self.task_id, self.policy, key)).fetchone()
        return (True, json.loads(row[0])) if row else (False, None)

    def put(self, key, value):
        with connect(self.db_path) as connection:
            connection.execute("INSERT INTO research_report_steps(task_id,policy,step_key,result_json) VALUES(?,?,?,?) "
                "ON CONFLICT(task_id,policy,step_key) DO NOTHING",
                (self.task_id, self.policy, key, json.dumps(value, ensure_ascii=False)))


class RunAccounting:
    """One durable active wall interval for the run, shared by concurrent calls.

    Leave the interval open after interruption or ownership loss. The next
    owner reconciles it before constructing deadlines. Between checkpoints we
    conservatively count elapsed wall time, including restart downtime; a lost
    process cannot turn an unfinished wait into fresh execution allowance.
    """

    def __init__(self, db_path, task_id):
        self.checkpoint = ReportCheckpoint(db_path, task_id, "run-accounting-v1")
        self.token = uuid.uuid4().hex
        self.started = False

    def charge(self, *, expected_lease, elapsed, report, close=False):
        state = self.checkpoint
        with connect(state.db_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            task = connection.execute("SELECT status,lease_until FROM tasks WHERE id=?", (state.task_id,)).fetchone()
            lease = expected_lease() if callable(expected_lease) else expected_lease
            allowed = {"running", "waiting_user", "waiting_approval", "done"} if close else {"running"}
            if (task is None or task["status"] not in allowed or task["lease_until"] != lease
                    or lease is not None and datetime.fromisoformat(lease) <= datetime.now(UTC)):
                raise ResearchHalted
            row = connection.execute("SELECT result_json FROM research_report_steps WHERE task_id=? AND policy=? AND step_key='active'",
                                     (state.task_id, state.policy)).fetchone()
            active = json.loads(row[0]) if row else None
            if self.started and (not active or active["token"] != self.token):
                raise ResearchHalted
            now = time.time()
            # Only a newly acquired owner uses the persisted wall interval.
            # Live checkpoints use monotonic elapsed time, once per run.
            seconds = max(0, now - active["started_at"]) if active and not self.started else elapsed
            report_seconds = seconds if (active["report"] if active else report) else 0
            run = connection.execute("SELECT usage_json,brief_json FROM research_runs WHERE task_id=?", (state.task_id,)).fetchone()
            usage, brief = json.loads(run["usage_json"]), json.loads(run["brief_json"])
            usage["seconds"] += seconds
            allowance = brief.get("report_allowance")
            if allowance and report_seconds:
                allowance["consumed_seconds"] += report_seconds
            connection.execute("UPDATE research_runs SET usage_json=?,brief_json=? WHERE task_id=?",
                               (json.dumps(usage), json.dumps(brief), state.task_id))
            interval = None if close else dict(token=self.token, started_at=now, report=report)
            connection.execute("INSERT INTO research_report_steps(task_id,policy,step_key,result_json) VALUES(?,?,'active',?) "
                "ON CONFLICT(task_id,policy,step_key) DO UPDATE SET result_json=excluded.result_json",
                (state.task_id, state.policy, json.dumps(interval)))
        self.started = not close
        return usage["seconds"], allowance["consumed_seconds"] if allowance else None
