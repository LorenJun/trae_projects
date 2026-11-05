"""五联赛实际强度读取审计；只追加观察证据，不写事实、制品或预测。"""
import argparse
import base64
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.feature_registry import FeatureRegistry, FeatureSpec, record_strength_features
from domain.prediction_evidence import BEIJING
from domain.team_strength import TeamStrengthService
from result_manager import ResultManager
from storage.backup import backup_ledger, file_digest, restore_ledger
from storage.input_objects import load_input_object, store_input_object
from storage.revisions import RevisionRepository

FIVE = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")


def audit(base_dir, output):
    base_dir = Path(base_dir).resolve()
    cutoff = datetime.now(BEIJING).date().isoformat()
    manager, repository = ResultManager(str(base_dir)), RevisionRepository(base_dir)
    facts = list(manager._iter_teams_rows())
    source_paths = {Path(row["source_path"]) for row in facts}
    before = {str(path): file_digest(path) for path in source_paths}
    service = TeamStrengthService(str(base_dir))
    rows = []
    for league in FIVE:
        fixtures = sorted((row for row in facts if row["league"] == league),
                          key=lambda row: (row["match_date"], row["match_time"], row["match_id"]))
        fixture = next((row for row in fixtures if row["match_date"] >= cutoff), None)
        if fixture is None:
            rows.append({"league": league, "status": "NO_FUTURE_LOCAL_FIXTURE", "production_qualified": False})
            continue
        strengths = {side: service.analyze_team_strength(league, fixture[side + "_team"],
                                                       match_date=fixture["match_date"])
                     for side in ("home", "away")}
        references = record_strength_features(
            base_dir, strengths, fixture_id=None, cutoff_date=fixture["match_date"],
            provider_version="audit_observed_only")
        values = {side + "_" + name: strengths[side][name]
                  for side in ("home", "away") for name in ("attack", "defense")}
        specs = [FeatureSpec(name, "relative_rate", "v2-observed", "team_strength") for name in values]
        snapshot = FeatureRegistry(specs).snapshot(
            values, references, repository=repository, fixture_id=None,
            as_of=datetime.now(BEIJING).isoformat(), cutoff_date=fixture["match_date"],
            provider_version="audit_observed_only")
        decoded, incomplete = set(), []
        for feature_name, reference in references.items():
            feature = repository.get_record(reference["record_id"])["payload"]
            package = feature["observed_input_package"]
            if not package["complete"]:
                incomplete.append(feature_name)
            for input_ref in package["references"]:
                item = repository.get_record(input_ref["record_id"])
                payload = item["payload"]
                text = load_input_object(repository, payload["body_object"])
                raw = text.encode("utf-8") if payload["body_codec"] == "utf8" else base64.b64decode(text)
                assert hashlib.sha256(raw).hexdigest() == payload["raw_sha256"]
                assert payload["available_at"] is None and payload["verified"] is False
                decoded.add(item["record_id"])
        rows.append({"league": league, "home_team": fixture["home_team"],
                     "away_team": fixture["away_team"], "cutoff_exclusive": fixture["match_date"],
                     "status": "OBSERVED", "observed_inputs_reloaded": len(decoded),
                     "incomplete_packages": incomplete, "production_qualified": snapshot["passed"],
                     "feature_references": references, "feature_snapshot": snapshot,
                     "strength_provenance": {side: strengths[side]["feature_provenance"]
                                             for side in ("home", "away")}})
    unchanged = all(file_digest(path) == fingerprint for path, fingerprint in before.items())
    result = {"status": "PASS" if unchanged and all(
        not row["production_qualified"] and not row.get("incomplete_packages") for row in rows) else "FAIL",
        "checked_at": datetime.now(BEIJING).isoformat(), "rows": rows,
        "facts_unchanged": unchanged, "historical_live_qualification_granted": False,
        "prediction_published": False, "source_hashes": before}
    Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


def recover_read_packages(base_dir, report_path, output):
    """只复制已有实际输入观察，验证独立备份恢复，不触碰原账本。"""
    source = RevisionRepository(base_dir)
    report = json.loads(Path(report_path).read_text())
    references = {}
    for row in report["rows"]:
        for reference in (row.get("feature_references") or {}).values():
            feature = source.get_record(reference["record_id"])["payload"]
            for ref in feature["observed_input_references"]:
                references[ref["record_id"]] = ref
    compared, byte_count = 0, 0
    with TemporaryDirectory(prefix=".feature-recovery-", dir=Path(output).parent) as temporary:
        root = Path(temporary)
        copy = RevisionRepository(root / "copy")
        for ref in references.values():
            item = source.get_record(ref["record_id"])
            assert item["payload_hash"] == ref["payload_hash"]
            payload = item["payload"]
            text = load_input_object(source, payload["body_object"])
            with copy.transaction() as connection:
                content = store_input_object(copy, text, connection=connection)
                copy.append_in_transaction(connection, "feature_input_observation", item["entity"],
                    {**payload, "body_object": content, "origin": "imported_recovery",
                     "original_record_id": item["record_id"], "available_at": None, "verified": False})
        backup = backup_ledger(root / "copy", root / "backup.sqlite3")
        restored = restore_ledger(root / "backup.sqlite3", root / "restored")
        target = RevisionRepository(root / "restored")
        for item in copy.list_records("feature_input_observation"):
            recovered = target.get_record(item["record_id"])
            assert recovered == item
            payload = item["payload"]
            first = load_input_object(copy, payload["body_object"])
            second = load_input_object(target, recovered["payload"]["body_object"])
            assert first == second and payload["available_at"] is None and payload["verified"] is False
            raw = first.encode("utf-8") if payload["body_codec"] == "utf8" else base64.b64decode(first)
            assert hashlib.sha256(raw).hexdigest() == payload["raw_sha256"]
            byte_count += len(raw)
            compared += 1
        result = {"status": "PASS", "source_observations": len(references),
                  "observations_compared": compared, "original_bytes_compared": byte_count,
                  "backup_records": backup["records"], "restored_records": restored["records"],
                  "restored_integrity": restored["integrity"],
                  "historical_live_qualification_granted": False, "sot_switched": False,
                  "scratch_cleaned": False}
    result["scratch_cleaned"] = not root.exists()
    Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--recover-report", type=Path)
    args = parser.parse_args()
    if args.recover_report:
        result = recover_read_packages(args.base_dir, args.recover_report, args.output)
        print(json.dumps(result, ensure_ascii=False))
    else:
        result = audit(args.base_dir, args.output)
        print(json.dumps({"status": result["status"], "facts_unchanged": result["facts_unchanged"],
                      "rows": [{key: row.get(key) for key in
                                ("league", "status", "observed_inputs_reloaded", "incomplete_packages",
                                 "production_qualified")} for row in result["rows"]]}, ensure_ascii=False))
    raise SystemExit(0 if result["status"] == "PASS" else 1)
