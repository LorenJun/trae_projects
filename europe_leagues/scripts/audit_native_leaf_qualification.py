"""只读原生叶资格审计；缺证保留原因，不重写旧记录或授予模型资格。"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.evidence_dependencies import feature_dependency_gate
from domain.native_qualification import _TransactionView, verify_native_leaf
from domain.prediction_evidence import BEIJING
from storage._jsonio import atomic_write_json
from storage.revisions import RevisionRepository


def audit(base_dir, output):
    path = RevisionRepository(base_dir).path
    clock = datetime.now(timezone.utc)
    now = clock.isoformat()
    cutoff = clock.astimezone(BEIJING).date().isoformat()
    report = {"as_of": now, "rows": [], "qualified": 0, "rejected": 0,
              "ledger_writes": 0, "source_times_rewritten": False,
              "model_activation_authorized": False, "sot_switched": False}
    if path.is_file():
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            connection.execute("BEGIN")
            view = _TransactionView(connection)
            for (record_id,) in connection.execute(
                    "SELECT record_id FROM revisions WHERE kind IN ('result_evidence','xg_evidence') "
                    "ORDER BY kind,entity,revision"):
                row = view.get_record(record_id)
                ref = {"record_id": record_id, "payload_hash": row["payload_hash"]}
                gate = feature_dependency_gate(view, ref, as_of=now, cutoff_date=cutoff)
                reason, native = None, None
                try:
                    native = verify_native_leaf(view, row, as_of=now, cutoff_date=cutoff)
                except (ValueError, KeyError, TypeError, OSError, AttributeError, OverflowError) as exc:
                    reason = str(exc)
                passed = gate["passed"] and native is not None
                report["qualified" if passed else "rejected"] += 1
                report["rows"].append({"reference": ref, "kind": row["kind"], "entity": row["entity"],
                    "recorded_at": row["recorded_at"], "match_date": row["payload"].get("match_date"),
                    "status": "QUALIFIED_LEAF_ONLY" if passed else "UNQUALIFIED",
                    "errors": gate["errors"], "native_error": reason,
                    "closure_hash": gate["closure_hash"] if passed else None})
        finally:
            connection.close()
    report["reasons"] = dict(Counter(reason for row in report["rows"] for reason in row["errors"]))
    report["status"] = "PASS_READONLY_AUDIT"
    atomic_write_json(output, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.base_dir, args.output)
    print(json.dumps({key: report[key] for key in
                      ("status", "qualified", "rejected", "ledger_writes")}))
