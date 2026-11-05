"""独立验收拒绝与恢复审计；构造记录只写临时库，真实库只读。"""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.model_acceptance import EvaluationPlanRegistry, package_hash
from domain.model_manifest import COMPONENTS, WINDOWS, ManifestRegistry, validate_manifest
from domain.prediction_evidence import BEIJING
from storage.backup import backup_ledger, restore_ledger, file_digest
from storage.revisions import RevisionRepository


def audit(base_dir):
    base = Path(base_dir)
    actual = RevisionRepository(base)
    protected = list(base.glob("*/teams_*.md")) + list(base.glob("config/*.json"))
    protected.append(base / ".okooo-scraper/runtime/prediction_archive.json")
    before = {str(path): file_digest(path) for path in protected if path.is_file()}
    activation_before = actual.list_records("model_activation")
    now = datetime.now(BEIJING)
    future = now + timedelta(days=365)
    with TemporaryDirectory(prefix="model_acceptance_audit_") as temporary:
        root = Path(temporary)
        windows = {name: {"start": (future + timedelta(days=3 * i)).isoformat(),
                          "end": (future + timedelta(days=3 * i + 1)).isoformat()}
                   for i, name in enumerate(WINDOWS)}
        manifest = {
            "league": "isolated_audit", "version": "isolated-v1", "input_schema": "audit-only",
            "activated_at": (future + timedelta(days=15)).isoformat(),
            "label_availability_cutoff": (future + timedelta(days=14)).isoformat(),
            "windows": windows, "components": {},
            "acceptance": {"passed": True, "mode": "LIVE_FROZEN",
                           "evaluation_plan_id": "isolated-audit"},
        }
        for name in COMPONENTS:
            raw = ("isolated:" + name).encode()
            (root / (name + ".bin")).write_bytes(raw)
            manifest["components"][name] = {
                "version": "isolated", "path": name + ".bin", "algorithm": "audit-only",
                "sha256": hashlib.sha256(raw).hexdigest()}
        clock = future + timedelta(days=16)
        unknown = validate_manifest(manifest, league="isolated_audit", as_of=clock, base_dir=root)
        plan = EvaluationPlanRegistry(root).register({
            "schema": 1, "plan_id": "isolated-audit", "league": "isolated_audit",
            "mode": "LIVE_FROZEN", "package_hash": package_hash(manifest), "windows": windows,
            "fixture_ids": ["isolated-fixture"], "max_trials": 1,
            "min_samples": 1, "min_days": 1, "limits": {"top1_accuracy": 50, "nll": 1, "brier": .6},
            "method": "expanding_walk_forward_same_day_exclusive",
            "stopping_rule": "complete_frozen_queue"})
        records = RevisionRepository(root)
        proof = records.append("model_acceptance", "isolated-audit", {
            "passed": True, "mode": "LIVE_FROZEN", "trial": 1, "plan": plan, "samples": []})
        forged = deepcopy(manifest)
        forged["acceptance"]["proof"] = proof
        empty = validate_manifest(forged, league="isolated_audit", as_of=clock, base_dir=root)
        records.append("model_activation", "isolated_audit", forged)
        direct = ManifestRegistry(root).resolve("isolated_audit", as_of=clock)
        backup = backup_ledger(root, root / "backup.sqlite3")
        restored_root = root / "restored"
        restored = restore_ledger(root / "backup.sqlite3", restored_root)
        for name in COMPONENTS:
            (restored_root / (name + ".bin")).write_bytes((root / (name + ".bin")).read_bytes())
        restored_records = RevisionRepository(restored_root)
        preserved = all(restored_records.get_record(row["record_id"]) == records.get_record(row["record_id"])
                        for kind in ("evaluation_plan", "model_acceptance", "model_activation")
                        for row in records.list_records(kind))
        recovered = validate_manifest(forged, league="isolated_audit", as_of=clock,
                                      base_dir=restored_root)
        checks = {
            "unknown_plan_rejected": not unknown["passed"],
            "self_reported_empty_acceptance_rejected": not empty["passed"],
            "direct_activation_rejected_on_resolve": direct is None,
            "original_record_identity_hash_time_preserved": preserved,
            "restored_acceptance_still_rejected": not recovered["passed"],
            "restored_activation_still_rejected": ManifestRegistry(restored_root).resolve(
                "isolated_audit", as_of=clock) is None,
        }
        recovery = {"backup_records": backup["records"], "restored_records": restored["records"],
                    "backup_sha256": backup["sha256"], "restored_sha256": restored["sha256"],
                    "qualification_promoted": False}
    checks["scratch_cleaned"] = not root.exists()
    checks["protected_inputs_unchanged"] = all(file_digest(path) == value for path, value in before.items())
    checks["real_activation_records_unchanged"] = actual.list_records("model_activation") == activation_before
    return {"status": "PASS" if all(checks.values()) else "FAIL", "checks": checks,
            "real_model_activation_count": len(activation_before),
            "real_evaluation_plan_count": len(actual.list_records("evaluation_plan")),
            "real_model_acceptance_count": len(actual.list_records("model_acceptance")),
            "recovery": recovery, "protected_hashes": before,
            "production_qualification_granted": False,
            "remaining_boundary": "independent_first_package_evaluator_and_native_dependencies_required"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.base_dir)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({key: report[key] for key in ("status", "checks", "real_model_activation_count")}))
    raise SystemExit(0 if report["status"] == "PASS" else 1)
