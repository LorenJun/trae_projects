"""Resume only absent cohorts after verified platform process_lost termination."""
import concurrent.futures
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import time

ROOT = Path("/Users/bytedance/trae_projects/europe_leagues")
BASE = Path("/tmp/draw_optimization_full_20261029")
PY = ROOT.parent / ".venv/bin/python3"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(gzip.decompress(path.read_bytes())) if path.suffix == ".gz" else json.loads(path.read_text())


def execute(arm, league, flags):
    output = BASE / arm
    command = [str(PY), "-B", str(ROOT / "scripts/replay_latest_accuracy.py"),
               "--inputs", str(ROOT.parent / "data_validation_2026-10-29/research_inputs.json.gz"),
               "--output", str(output), "--league", league, *flags]
    start = time.monotonic()
    with (output / (league + ".resumed.log")).open("x") as stream:
        result = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
    assert result.returncode == 0, (arm, league, result.returncode)
    data = load(output / f"latest_{league}.json.gz")
    assert not data["failures"] and all(data["checks"].values())
    assert data["source_hashes"] == PLAN["source_hashes"]
    print("RESUMED_COMPLETE", arm, league, flush=True)
    return {"arm": arm, "league": league, "seconds": time.monotonic()-start,
            "recovered_after": "process_lost"}


if __name__ == "__main__":
    PLAN = load(BASE / "plan.json")
    for key in ("code_hashes", "source_hashes"):
        assert all(sha(ROOT / p) == h for p, h in PLAN[key].items()), key
    assert sha(ROOT.parent / "data_validation_2026-10-29/research_inputs.json.gz") == PLAN["input_sha256"]
    assert not (BASE / "completed_manifest.json").exists()
    before = load(BASE / "progress.json")
    preserved, missing = {}, []
    for arm, flags in PLAN["arms"].items():
        for league in PLAN["leagues"]:
            path = BASE / arm / f"latest_{league}.json.gz"
            if path.exists():
                assert arm+"/"+league in load(BASE / "incremental_audit.json")["cohorts"]
                preserved[str(path.relative_to(BASE))] = sha(path)
            else:
                missing.append((arm, league, flags))
    assert len(preserved) == before["completed"] == 94 and len(missing) == 6
    (BASE / "progress_before_recovery.json").write_text(json.dumps(before, indent=2))
    recovery = {
        "reason": "platform_recorded_process_lost",
        "original_tasks": ["dc433d1220ef911ce66fb2038a514ff7",
                           "670ff99563583b472eb42c6a0f36edfd"],
        "original_processes_confirmed_absent": [23547, 25296],
        "preserved_cohorts": preserved,
        "resumed_cohorts": [a+"/"+l for a, l, _ in missing],
        "max_workers": 3,
        "same_code_sources_inputs": True,
        "original_partial_logs_preserved": True,
    }
    (BASE / "recovery.json").write_text(json.dumps(recovery, indent=2))
    completed = before["results"]
    print("RECOVERY_STARTED", len(missing), "PRESERVED", len(preserved), flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(execute, *job) for job in missing]
        for future in concurrent.futures.as_completed(futures):
            completed.append(future.result())
            (BASE / "progress.json").write_text(json.dumps(
                {"completed": len(completed), "total": 100, "results": completed}, indent=2))
    for path, digest in preserved.items():
        assert sha(BASE / path) == digest, ("preserved_output_changed", path)
    for key in ("code_hashes", "source_hashes"):
        assert all(sha(ROOT / p) == h for p, h in PLAN[key].items()), key
    files = {str(p.relative_to(BASE)): sha(p) for p in BASE.rglob("*.json.gz")}
    (BASE / "completed_manifest.json").write_text(json.dumps({
        "actual_cli_execution": True, "code_hashes": PLAN["code_hashes"],
        "source_hashes": PLAN["source_hashes"], "input_sha256": PLAN["input_sha256"],
        "output_hashes": files, "completed_arms": list(PLAN["arms"]),
        "evaluation_mode": "postmatch_refetch_research",
        "recovery_manifest": "recovery.json",
    }, indent=2))
    print("ALL_ARMS_COMPLETE", 100, flush=True)
    with Path("/tmp/draw_optimization_report_recovery_20261029.log").open("x") as stream:
        result = subprocess.run([str(PY), "-B", "/tmp/summarize_draw_optimization_20261029.py"],
                                cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
    assert result.returncode == 0, ("report_failed", result.returncode)
    print("AUDIT_REPORT_COMPLETE", flush=True)
