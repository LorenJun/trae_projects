"""只读实际执行根审计；无伪赛事、不注册候选、不激活模型。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domain import candidate_execution
from domain.model_manifest import validate_manifest
from storage.revisions import RevisionRepository, digest


def audit(base_dir):
    repository = RevisionRepository(base_dir)
    counts = {kind: len(repository.list_records(kind)) for kind in (
        "candidate_plan", "candidate_attempt", "candidate_receipt",
        "candidate_acceptance", "model_activation", "published_prediction")}
    fingerprint = candidate_execution.execution_fingerprint()
    initial_hash = digest(fingerprint)
    actual = candidate_execution.calculate_candidate
    original_code = actual.__code__
    reason = None
    try:
        # Alter only this process's loaded function, without touching disk or
        # any shared ledger. Keep name/module intact to exercise code checking.
        actual.__code__ = (lambda documents, market, feature_snapshot: {"forged": True}).__code__
        try:
            candidate_execution.execution_fingerprint()
        except ValueError as exc:
            reason = str(exc)
        if not reason or "candidate_loaded_code_mismatch:" not in reason:
            raise ValueError("actual_loaded_function_mutation_not_rejected")
    finally:
        actual.__code__ = original_code
    restored = candidate_execution.execution_fingerprint()
    if digest(restored) != initial_hash:
        raise ValueError("execution_root_not_restored")
    now = datetime.now(timezone.utc).isoformat()
    # A caller boolean without a bound first-package proof still fails.
    rejected = validate_manifest({"league": "audit-only",
        "acceptance": {"passed": True, "mode": "CANDIDATE_FROZEN", "evaluation_plan_id": "audit-only"}},
        league="audit-only", as_of=now, base_dir=base_dir)
    if rejected["passed"]:
        raise ValueError("unbound_candidate_manifest_not_rejected")
    return {"status": "PASS_READONLY_EXECUTION_ROOT", "checked_at": now,
            "fingerprint_sha256": initial_hash, "source_files": len(fingerprint["sources"]),
            "loaded_functions": len(fingerprint["loaded_codes"]),
            "stdlib_and_extensions": len(fingerprint["environment"]["stdlib"]),
            "actual_loaded_code_mutation_rejected": reason,
            "restored_fingerprint_matches": True, "unbound_manifest_rejected": True,
            "registry_inventory": counts, "ledger_writes": 0,
            "production_activation_performed": False, "real_model_benefit_proven": False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-dir", default=str(ROOT))
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = audit(Path(args.base_dir))
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
