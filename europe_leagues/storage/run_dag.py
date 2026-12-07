"""持久节点账本：固定输入、租约恢复、期限和有界错误重试。"""
from datetime import datetime, timedelta
import json
from uuid import uuid4

from runtime.evidence_clock import BEIJING, parse_time
from storage.revisions import RevisionRepository, RevisionConflict, digest
from runtime.code_version import SourceChanged


class RunDAG:
    def __init__(self, base_dir):
        self.records = RevisionRepository(base_dir)

    def create(self, *, run_id, as_of, deadline, inputs, nodes):
        clock, expiry = parse_time(as_of), parse_time(deadline)
        if not clock or not expiry or expiry <= clock or not run_id or not isinstance(nodes, dict):
            raise ValueError("run_schema_invalid")
        visited, active = set(), set()

        def visit(name):
            if name in active or name not in nodes:
                raise ValueError("invalid_dag")
            if name in visited:
                return
            active.add(name)
            for dependency in nodes[name]:
                visit(dependency)
            active.remove(name)
            visited.add(name)

        for name in nodes:
            visit(name)
        payload = {"run_id": run_id, "as_of": clock.isoformat(), "deadline": expiry.isoformat(),
                   "inputs": inputs, "input_hash": digest(inputs), "nodes": nodes}
        with self.records.transaction() as connection:
            reference = self.records.append_in_transaction(
                connection, "dag_run", run_id, payload, idempotency_key=run_id)
            connection.execute("""CREATE TABLE IF NOT EXISTS dag_nodes(
                run_id TEXT NOT NULL,node TEXT NOT NULL,status TEXT NOT NULL,
                attempt INTEGER NOT NULL DEFAULT 0,lease_until TEXT,token TEXT,
                output TEXT,retry_at TEXT,error TEXT,PRIMARY KEY(run_id,node))""")
            for node in nodes:
                connection.execute("INSERT OR IGNORE INTO dag_nodes(run_id,node,status) VALUES(?,?,'PENDING')",
                                   (run_id, node))
        return reference

    def execute(self, run_id, node, function, *, now=None, max_attempts=2, lease_seconds=120):
        clock = now or datetime.now(BEIJING)
        if not isinstance(lease_seconds, (int, float)) or not 1 <= lease_seconds <= 3600:
            raise ValueError("node_lease_invalid")
        history = self.records.history("dag_run", run_id)
        if not history:
            raise ValueError("run_not_found")
        run = history[-1]["payload"]
        if node not in run["nodes"]:
            raise ValueError("node_not_registered")
        token = str(uuid4())
        with self.records.transaction() as connection:
            row = connection.execute("SELECT status,attempt,lease_until,output,retry_at FROM dag_nodes "
                                     "WHERE run_id=? AND node=?", (run_id, node)).fetchone()
            if clock >= parse_time(run["deadline"]):
                connection.execute("UPDATE dag_nodes SET status='CANCELLED',error='deadline_exceeded' "
                                   "WHERE run_id=? AND node=?", (run_id, node))
                return {"status": "CANCELLED", "reason": "deadline_exceeded"}
            if row[0] == "SUCCEEDED":
                return {"status": "SUCCEEDED", "output": json.loads(row[3]), "reused": True}
            if row[0] in ("FAILED", "CANCELLED"):
                return {"status": row[0]}
            if ((row[0] == "RUNNING" and parse_time(row[2]) and parse_time(row[2]) > clock)
                    or (parse_time(row[4]) and parse_time(row[4]) > clock)):
                return {"status": "WAIT"}
            if row[1] >= max_attempts:
                connection.execute("UPDATE dag_nodes SET status='FAILED',error='retry_budget_exhausted' "
                                   "WHERE run_id=? AND node=?", (run_id, node))
                return {"status": "FAILED", "reason": "retry_budget_exhausted"}
            for dependency in run["nodes"][node]:
                status = connection.execute("SELECT status FROM dag_nodes WHERE run_id=? AND node=?",
                                            (run_id, dependency)).fetchone()[0]
                if status != "SUCCEEDED":
                    return {"status": "DEPENDENCY_WAIT"}
            connection.execute("UPDATE dag_nodes SET status='RUNNING',attempt=attempt+1,lease_until=?,token=? "
                               "WHERE run_id=? AND node=?",
                               (min(clock + timedelta(seconds=lease_seconds),
                                    parse_time(run["deadline"])).isoformat(), token, run_id, node))
            self.records.append_in_transaction(connection, "dag_event", run_id + ":" + node,
                                               {"status": "RUNNING", "at": clock.isoformat(),
                                                "input_hash": run["input_hash"], "token": token})
        output, error, retry_at = None, None, None
        try:
            output = function(run["inputs"], idempotency_key=run_id + ":" + node)
            digest(output)
            status = "SUCCEEDED"
        except SourceChanged:
            self.cancel(run_id, reason="code_version_changed")
            raise
        except Exception as exc:
            error = type(exc).__name__
            retryable = isinstance(exc, (TimeoutError, ConnectionError))
            status = "RETRYABLE" if retryable and row[1] + 1 < max_attempts else "FAILED"
            if status == "RETRYABLE":
                try:
                    delay = min(360, max(8, float(getattr(exc, "retry_after", 8))))
                except (TypeError, ValueError, OverflowError):
                    delay = 8
                retry_at = (clock + timedelta(seconds=delay)).isoformat()
        finish = now or datetime.now(BEIJING)
        if finish >= parse_time(run["deadline"]):
            status, error, output = "CANCELLED", "deadline_exceeded", None
        with self.records.transaction() as connection:
            changed = connection.execute(
                "UPDATE dag_nodes SET status=?,lease_until=NULL,output=?,retry_at=?,error=? "
                "WHERE run_id=? AND node=? AND token=?",
                (status, json.dumps(output, ensure_ascii=False), retry_at, error, run_id, node, token)).rowcount
            if not changed:
                raise RevisionConflict("node_lease_lost")
            self.records.append_in_transaction(connection, "dag_event", run_id + ":" + node,
                {"status": status, "at": finish.isoformat(), "error": error,
                 "output_hash": digest(output), "token": token})
        return {"status": status, "output": output, "error": error}

    def cancel(self, run_id, *, reason):
        if not reason:
            raise ValueError("cancellation_reason_required")
        with self.records.transaction() as connection:
            connection.execute("UPDATE dag_nodes SET status='CANCELLED',error=?,token=NULL,"
                               "lease_until=NULL,output=NULL WHERE run_id=?", (reason, run_id))
            self.records.append_in_transaction(connection, "dag_cancel", run_id, {"reason": reason})
