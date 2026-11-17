"""Durable synthesis checkpoints, independent of disposable PDF scratch files."""
import json

from app.db.sqlite import connect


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
