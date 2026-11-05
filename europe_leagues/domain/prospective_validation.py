"""Immutable execution provenance and read-only daily, version-cohort validation."""

from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
import marshal
from pathlib import Path

from domain.prediction_evidence import certified_evaluation_entries, metrics, probabilities

SCHEMA = "prospective_v1"
DEPENDENCY_COVERAGE = "prediction_dependencies_v2"


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    allow_nan=False).encode()).hexdigest()


def execution_manifest(base_dir, run):
    """Capture code/config at first inference, including the loaded run bytecode."""
    root = Path(__file__).resolve().parents[1]
    files = {}
    stamps = {}
    paths = [p for p in root.glob("*.py") if not p.name.startswith("test_")]
    for directory in ("domain", "models", "runtime", "storage", "collectors", "app", "harness", "scripts", "presentation"):
        paths += list((root / directory).rglob("*.py"))
    registry = root.parent / "agent_runtime_registry.py"
    if registry.is_file():
        paths.append(registry)
    for path in sorted(set(paths)):
        relative = ("workspace/agent_runtime_registry.py" if path == registry
                    else str(path.relative_to(root)))
        files[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
        stamps[str(path)] = (path.stat().st_mtime_ns, path.stat().st_size)
    config = {}
    for path in sorted((Path(base_dir) / "config").glob("*.json")):
        config[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        stamps[str(path)] = (path.stat().st_mtime_ns, path.stat().st_size)
    manifest = {"schema": SCHEMA, "code_hashes": files, "config_hashes": config,
                "loaded_run_hash": hashlib.sha256(marshal.dumps(run.__code__)).hexdigest(),
                "dependency_coverage": DEPENDENCY_COVERAGE}
    manifest["version_hash"] = fingerprint(manifest)
    return manifest, stamps


def freeze_execution(manifest, stamps, *, league, match_date, stages, inputs):
    changed = []
    for filename, stamp in stamps.items():
        try:
            stat = Path(filename).stat()
            if (stat.st_mtime_ns, stat.st_size) != stamp:
                changed.append(filename)
        except OSError:
            changed.append(filename)
    payload = {
        "schema": SCHEMA, "manifest": manifest, "league": league,
        "match_date": match_date, "frozen_at": datetime.now().isoformat(),
        "stages": stages, "input_hash": fingerprint(inputs),
        "source_stable": not changed, "changed_files": changed,
    }
    payload["payload_hash"] = fingerprint(payload)
    return payload


def execution_status(version, entry):
    audit = version.get("execution_provenance") or {}
    if audit.get("schema") != SCHEMA:
        return "missing_execution_provenance"
    try:
        payload = {k: v for k, v in audit.items() if k != "payload_hash"}
        if audit.get("payload_hash") != fingerprint(payload):
            return "execution_payload_mismatch"
        manifest = audit["manifest"]
        if manifest.get("version_hash") != fingerprint({
            k: v for k, v in manifest.items() if k != "version_hash"
        }):
            return "execution_version_mismatch"
        if manifest.get("dependency_coverage") != DEPENDENCY_COVERAGE:
            return "incomplete_execution_dependencies"
        if not audit.get("source_stable"):
            return "execution_source_changed"
        if audit["league"] != entry["league"] or audit["match_date"] != entry["match_date"]:
            return "execution_identity_mismatch"
        from domain.prediction_evidence import parse_time
        frozen, generated = parse_time(audit["frozen_at"]), parse_time(version["generated_at"])
        recorded = parse_time(version["recorded_at"])
        if not frozen or not generated or not recorded or not frozen <= generated <= recorded:
            return "execution_time_mismatch"
        stages = audit["stages"]
        final = probabilities(stages["final"])
        actual_final = probabilities(version.get("final_probabilities"))
        if final is None or final != actual_final:
            return "execution_final_mismatch"
        if probabilities(stages.get("market_fused")) is None:
            return "missing_execution_baseline"
    except (KeyError, TypeError, ValueError):
        return "invalid_execution_provenance"
    return "verified_execution"


def daily_validation(archive, *, before_date):
    """Same-day results never increase that day's prior count; cohorts never mix."""
    entries, excluded = certified_evaluation_entries(archive, before_date=before_date)
    cohorts = defaultdict(lambda: defaultdict(list))
    status_counts = Counter()
    historical = Counter()
    for entry, version in entries:
        historical[entry["league"]] += 1
        status = execution_status(version, entry)
        status_counts[status] += 1
        if status != "verified_execution":
            continue
        audit = version["execution_provenance"]
        cohort = (entry["league"], audit["manifest"]["version_hash"])
        cohorts[cohort][entry["match_date"]].append((entry, audit))
    output = []
    for (league, version_hash), days in sorted(cohorts.items()):
        prior = 0
        for day, rows in sorted(days.items()):
            stages = defaultdict(list)
            for entry, audit in rows:
                y = ("home", "draw", "away").index(entry["actual_winner"])
                for name, value in audit["stages"].items():
                    p = probabilities(value)
                    if p is not None:
                        stages[name].append((p, y))
            output.append({
                "league": league, "version_hash": version_hash, "match_date": day,
                "prior_cohort_samples": prior, "samples": len(rows),
                "stage_metrics": {name: metrics(values) for name, values in stages.items()},
                "training_cutoff_exclusive": day, "deployment_authorized": False,
            })
            prior += len(rows)
    return {"schema": SCHEMA, "before_date": before_date,
            "certified_historical_counts": dict(historical),
            "execution_status_counts": dict(status_counts), "identity_exclusions": excluded,
            "daily_cohorts": output, "deployment_authorized": False,
            "note": "Version-cohort descriptive monitoring; no fitting or automatic promotion."}
