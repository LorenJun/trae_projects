"""Execute independent full-chain research arms; keep intermediate output outside repo."""
import concurrent.futures
import gzip
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path("/Users/bytedance/trae_projects/europe_leagues")
sys.path.insert(0, str(ROOT / "scripts"))
import replay_latest_accuracy as replay

INPUT = ROOT.parent / "data_validation_2026-10-29/research_inputs.json.gz"
OUTPUT = Path("/tmp/draw_optimization_full_20261029")
PYTHON = ROOT.parent / ".venv/bin/python3"
MODELS = ("poisson", "dixon_coles", "elo", "glicko", "logistic_regression",
          "random_forest", "xg", "bayesian", "expert")
SOURCES = ("historical_market_similarity", "review_learning", "match_intelligence",
           "totals_market", "market_movement", "outcome_temperature_calibration",
           "league_direction_guard", "final_direction_arbitration", "draw_market_confirmation")
ARMS = {"baseline": [], "unified_candidates": ["--candidate-arbitration"],
        **{"without_model_" + name: ["--disable-model", name] for name in MODELS},
        **{"without_source_" + name: ["--disable-source", name] for name in SOURCES}}


def execute(arm, league):
    folder = OUTPUT / arm
    command = [str(PYTHON), "-B", str(ROOT / "scripts/replay_latest_accuracy.py"),
               "--inputs", str(INPUT), "--output", str(folder), "--league", league, *ARMS[arm]]
    start = time.monotonic()
    with (folder / (league + ".log")).open("w") as stream:
        result = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"{arm}/{league}: {result.returncode}; see {folder}/{league}.log")
    payload = replay.load(folder / f"latest_{league}.json.gz")
    assert not payload["failures"] and all(payload["checks"].values())
    assert payload["source_hashes"] == SOURCE_HASHES
    duration = time.monotonic() - start
    print(f"COMPLETE {arm} {league} n={len(payload['matches'])} seconds={duration:.1f}", flush=True)
    return {"arm": arm, "league": league, "seconds": duration}


if __name__ == "__main__":
    if OUTPUT.exists():
        raise RuntimeError("Use a new output to preserve evidence")
    OUTPUT.mkdir()
    CODE_HASHES = {str(p.relative_to(ROOT)): replay.sha(p) for p in replay.code_files()}
    SOURCE_HASHES = {str(p.relative_to(ROOT)): replay.sha(p) for p in replay.source_files()}
    for arm in ARMS:
        (OUTPUT / arm).mkdir()
    shutil.copyfile(INPUT, OUTPUT / "audited_inputs.json.gz")
    (OUTPUT / "plan.json").write_text(json.dumps({
        "arms": ARMS, "leagues": replay.LEAGUES, "input_sha256": replay.sha(INPUT),
        "code_hashes": CODE_HASHES, "source_hashes": SOURCE_HASHES,
        "evaluation_mode": "postmatch_refetch_research", "max_workers": 5,
    }, ensure_ascii=False, indent=2))
    completed = []
    tasks = [(arm, league) for arm in ARMS for league in replay.LEAGUES]
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(execute, arm, league): (arm, league) for arm, league in tasks}
        for future in concurrent.futures.as_completed(futures):
            completed.append(future.result())
            (OUTPUT / "progress.json").write_text(json.dumps({
                "completed": len(completed), "total": len(tasks), "results": completed,
            }, indent=2))
    assert all(replay.sha(ROOT / p) == h for p, h in CODE_HASHES.items())
    assert all(replay.sha(ROOT / p) == h for p, h in SOURCE_HASHES.items())
    files = {str(p.relative_to(OUTPUT)): replay.sha(p)
             for p in OUTPUT.rglob("*.json.gz")}
    (OUTPUT / "completed_manifest.json").write_text(json.dumps({
        "actual_cli_execution": True, "code_hashes": CODE_HASHES,
        "source_hashes": SOURCE_HASHES, "input_sha256": replay.sha(INPUT),
        "output_hashes": files, "completed_arms": list(ARMS),
        "evaluation_mode": "postmatch_refetch_research",
    }, ensure_ascii=False, indent=2))
    print("ALL_ARMS_COMPLETE", len(tasks), flush=True)
