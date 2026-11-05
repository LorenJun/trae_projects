"""复核真实研究候选的原文、幂等登记和隔离备份恢复；不授予LIVE资格。"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.model_manifest import ManifestRegistry, COMPONENTS, WINDOWS
from domain.training_candidates import TrainingCandidateRegistry
from storage.backup import backup_ledger, file_digest, restore_ledger


def audit(base_dir, candidate_output, output):
    base_dir, candidate_output = Path(base_dir), Path(candidate_output)
    registry = TrainingCandidateRegistry(base_dir)
    references = json.loads((candidate_output / "candidate_registration.json").read_text())
    if not references:
        raise ValueError("candidate_audit_empty")
    protected = list(base_dir.glob("*/teams_*.md")) + list(base_dir.glob("config/*.json"))
    before = {str(path): file_digest(path) for path in protected}
    rows, total = [], 0
    with TemporaryDirectory(prefix=".training-recovery-", dir=Path(output).parent) as temporary:
        root = Path(temporary)
        isolated = TrainingCandidateRegistry(root / "copy")
        copies = {}
        for league, reference in references.items():
            actual = registry.resolve(reference)
            body, documents = actual["record"]["payload"], actual["documents"]
            if body["league"] != league:
                raise ValueError("candidate_audit_league_mismatch")
            for name, raw in documents["artifacts"].items():
                if (candidate_output / name).read_bytes() != raw:
                    raise ValueError("candidate_export_content_mismatch")
                total += len(raw)
            first = isolated.register_research(
                league=league, producer=body["producer"], artifacts=documents["artifacts"],
                inputs=documents["inputs"], metadata=body["metadata"])
            second = isolated.register_research(
                league=league, producer=body["producer"], artifacts=documents["artifacts"],
                inputs=documents["inputs"], metadata=body["metadata"])
            if first != second or first["record_id"] != reference["record_id"]:
                raise ValueError("candidate_idempotency_mismatch")
            try:
                isolated.resolve({**first, "payload_hash": "invalid"})
            except ValueError:
                pass
            else:
                raise ValueError("candidate_hash_tamper_accepted")
            # A complete-looking caller manifest still must not promote research.
            manifest = {
                "league": league, "version": "isolated-research-promotion-probe",
                "input_schema": "audit", "activated_at": "2030-01-01T00:00:00+00:00",
                "label_availability_cutoff": "2029-12-31T00:00:00+00:00",
                "acceptance": {"passed": True, "mode": "LIVE_FROZEN", "evaluation_plan_id": "probe"},
                "windows": {name: {"start": f"2029-0{i + 1}-01T00:00:00+00:00",
                                   "end": f"2029-0{i + 1}-02T00:00:00+00:00"}
                            for i, name in enumerate(WINDOWS)},
                "components": {}, "training_candidate": first}
            for name in COMPONENTS:
                path = root / "copy" / (name + ".json")
                raw = b'{"audit_only":true}\n'
                path.write_bytes(raw)
                manifest["components"][name] = {
                    "version": "audit", "algorithm": "probe", "path": path.name,
                    "sha256": hashlib.sha256(raw).hexdigest()}
            try:
                ManifestRegistry(root / "copy").activate(manifest, now=manifest["activated_at"])
            except ValueError as exc:
                if "manifest_candidate_not_live_qualified" not in str(exc):
                    raise
            else:
                raise ValueError("research_candidate_activated")
            copies[league] = first
            rows.append({"league": league, "candidate_id": reference["record_id"],
                         "artifact_count": len(documents["artifacts"]),
                         "input_count": len(documents["inputs"]),
                         "idempotency_passed": True, "tamper_rejected": True,
                         "research_activation_rejected": True})
        backup = backup_ledger(root / "copy", root / "backup.sqlite3")
        recovered = restore_ledger(root / "backup.sqlite3", root / "restored")
        restored = TrainingCandidateRegistry(root / "restored")
        for reference in copies.values():
            if isolated.resolve(reference) != restored.resolve(reference):
                raise ValueError("candidate_recovery_mismatch")
        if isolated.repository.list_records("model_activation"):
            raise ValueError("candidate_audit_unexpected_activation")
    unchanged = all(file_digest(path) == fingerprint for path, fingerprint in before.items())
    if not unchanged:
        raise ValueError("candidate_audit_protected_input_changed")
    result = {
        "status": "PASS", "checked_at": datetime.now(timezone.utc).isoformat(),
        "rows": rows, "export_bytes_compared": total,
        "backup_records": backup["records"], "restored_records": recovered["records"],
        "scratch_cleaned": not root.exists(), "protected_input_hashes": before,
        "config_and_facts_unchanged_during_audit": unchanged,
        "historical_live_qualification_granted": False, "production_activation_performed": False,
        "note": "Real candidate documents; isolated promotion probe is synthetic, not model acceptance."}
    Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--candidate-output", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.base_dir, args.candidate_output, args.output)
    print(json.dumps({key: result[key] for key in (
        "status", "rows", "export_bytes_compared", "backup_records", "restored_records",
        "scratch_cleaned", "config_and_facts_unchanged_during_audit")}, ensure_ascii=False))
