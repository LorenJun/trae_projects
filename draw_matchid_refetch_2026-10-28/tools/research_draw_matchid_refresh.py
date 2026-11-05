"""Refetch exact draw MatchIDs into research storage, never overwrite prematch evidence.

Each CLI fetch stops at verification without fingerprint reentry. A wall stops the
whole batch. Resume explicitly after human verification; existing fresh research
files are audited rather than mistaken for new network requests.
"""

import argparse
from collections import Counter
from datetime import datetime
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]/"europe_leagues"
sys.path.insert(0, str(ROOT))
from domain.market_quality import assess_full_real_market

LEAGUE_CN = dict(zip(
    ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1"),
    ("英超", "西甲", "意甲", "德甲", "法甲")))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def blocked(value):
    if isinstance(value, dict):
        return bool(value.get("blocked") or value.get("verification_required")
                    or value.get("status") == "verification_required"
                    or any(blocked(v) for v in value.values()))
    return isinstance(value, list) and any(blocked(v) for v in value)


def audit(path, record):
    payload = json.loads(path.read_text())
    gate = assess_full_real_market(payload)
    identity = (str(payload.get("match_id")) == str(record["external_match_id"])
                and payload.get("match_date") == record["date"]
                and payload.get("home_team") == record["home"]
                and payload.get("away_team") == record["away"])
    status = ("verification_required" if blocked(payload) else
              "identity_mismatch" if not identity else
              "complete" if gate["passed"] else "partial")
    return {"status": status, "path": str(path), "sha256": sha(path),
            "captured_at": payload.get("captured_at"), "market_quality_gate": gate,
            "request_metadata_matches": identity,
            "independent_identity_verified": bool(payload.get("identity_verified")),
            "prematch_training_eligible": False,
            "reason": "Historical refetch captured after result; research comparison only"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.inputs = args.inputs.resolve()
    inputs_hash = sha(args.inputs)
    with gzip.open(args.inputs, "rt") as stream:
        jobs = json.load(stream)["jobs"]
    draws = [j["record"] for j in jobs
             if len(set(j["record"]["actual"].split("-"))) == 1]
    draws.sort(key=lambda r: (r["date"], r["match_id"]), reverse=True)
    args.output.mkdir(parents=True, exist_ok=True)
    raw = args.output / "raw"
    raw.mkdir(exist_ok=True)
    records = [{"record": r, "status": "pending"} for r in draws]
    source_hashes = {str(ROOT/r["source"]): sha(ROOT/r["source"])
                     for r in draws if (ROOT/r["source"]).is_file()}
    manifest = {"generated_at": datetime.now().isoformat(), "target_count": len(draws),
                "inputs_sha256": inputs_hash, "source_hashes": source_hashes,
                "historical_refetch_training_prohibited": True, "matches": records}

    def save():
        manifest["counts"] = dict(Counter(r["status"] for r in records))
        manifest["original_sources_unchanged"] = (
            sha(args.inputs) == inputs_hash and
            all(sha(Path(p)) == h for p, h in source_hashes.items()))
        assert manifest["original_sources_unchanged"]
        (args.output/"fetch_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2))

    save()
    for item in records:
        r = item["record"]
        directory = raw/str(r["external_match_id"])
        directory.mkdir(exist_ok=True)
        existing = sorted(directory.glob("*.json"))
        if not existing:
            # Invoke the actual scraper main with recovery disabled in this child
            # process only. Production code/policies and browser fingerprints stay
            # untouched; a CAPTCHA is never retried or worked around.
            bootstrap = ("import sys;sys.path.insert(0,sys.argv.pop(1));"
                         "import okooo_save_snapshot as s;s.OUZHI_RETRY_WAITS=[];"
                         "s._run_with_verification_reentry=lambda runner,cf,sp:runner(cf,sp);"
                         "native_popen=s.subprocess.Popen;"
                         "s.subprocess.Popen=lambda cmd,*a,**kw:native_popen("
                         "cmd+['--disable-crashpad-for-testing'] "
                         "if isinstance(cmd,list) and 'Chrome' in cmd[0] else cmd,*a,**kw);"
                         "s.main()")
            cmd = [sys.executable, "-B", "-c", bootstrap, str(ROOT),
                   "--driver", "local-chrome", "--league", LEAGUE_CN[r["league"]],
                   "--team1", r["home"], "--team2", r["away"],
                   "--date", r["date"], "--time", r["match_time"],
                   "--match-id", str(r["external_match_id"]),
                   "--out-dir", str(directory), "--no-league-subdir",
                   "--no-odds-fresh-session"]
            item["command"] = cmd[5:]
            print("FETCH", r["external_match_id"], r["date"], r["home"], r["away"], flush=True)
            try:
                run = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                                     timeout=args.timeout)
                item["returncode"] = run.returncode
                item["stderr_excerpt"] = run.stderr[-2500:]
                item["stdout_excerpt"] = run.stdout[-1500:]
            except subprocess.TimeoutExpired:
                item.update(status="fetch_failed", error="fetch_timeout")
            existing = sorted(directory.glob("*.json"))
        else:
            item["fresh_research_file_reused"] = True
        if existing:
            item.update(audit(existing[-1], r))
        elif item["status"] == "pending":
            item.update(status="fetch_failed", error="no_snapshot_returned")
        save()
        print("RESULT", r["external_match_id"], item["status"], manifest["counts"], flush=True)
        if item["status"] == "verification_required":
            manifest["stop_reason"] = "human_verification_required"
            for remaining in records:
                if remaining["status"] == "pending":
                    remaining["status"] = "awaiting_verification"
            save()
            break
    print(json.dumps(manifest["counts"], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
