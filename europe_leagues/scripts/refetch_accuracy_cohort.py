"""Refetch an entire immutable evaluation cohort into research-only storage.

Resume only this batch's captured files. A verification wall stops the batch.
Original prematch freezes and training configuration are never overwritten.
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.market_quality import assess_full_real_market

LEAGUE_CN = dict(zip(
    ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1"),
    ("英超", "西甲", "意甲", "德甲", "法甲")))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verification(value):
    if isinstance(value, dict):
        return bool(value.get("verification_required")
                    or value.get("status") == "verification_required"
                    or value.get("blocked")
                    or any(verification(v) for v in value.values()))
    return isinstance(value, list) and any(verification(v) for v in value)


def audit(path, record):
    payload = json.loads(path.read_text())
    gate = assess_full_real_market(payload)
    identity = (
        str(payload.get("match_id")) == str(record["external_match_id"])
        and payload.get("match_date") == record["date"]
        and payload.get("home_team") == record["home"]
        and payload.get("away_team") == record["away"])
    return {
        "status": "verification_required" if verification(payload) else
                  "identity_mismatch" if not identity else
                  "complete" if gate["passed"] else "partial",
        "path": str(path.resolve()), "sha256": sha(path),
        "captured_at": payload.get("captured_at"),
        "market_quality_gate": gate, "request_metadata_matches": identity,
        "independent_identity_verified": bool(payload.get("identity_verified")),
        "prematch_training_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed-manifest", type=Path)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    args.inputs = args.inputs.resolve()
    args.output = args.output.resolve()
    inputs_hash = sha(args.inputs)
    with gzip.open(args.inputs, "rt") as stream:
        jobs = json.load(stream)["jobs"]
    records = [{"record": j["record"], "status": "pending"} for j in jobs]
    source_hashes = {str(ROOT / r["record"]["source"]): sha(ROOT / r["record"]["source"])
                     for r in records if (ROOT / r["record"]["source"]).is_file()}
    args.output.mkdir(parents=True, exist_ok=True)
    raw = args.output / "raw"
    raw.mkdir(exist_ok=True)
    seeds = {}
    if args.seed_manifest:
        seed = json.loads(args.seed_manifest.read_text())
        if seed["inputs_sha256"] != inputs_hash:
            raise ValueError("Seed cohort does not match immutable input cohort")
        seeds = {r["record"]["match_id"]: r for r in seed["matches"]}
    manifest = {
        "generated_at": datetime.now().isoformat(), "target_count": len(records),
        "inputs_sha256": inputs_hash, "source_hashes": source_hashes,
        "historical_refetch_training_prohibited": True, "matches": records,
        "evaluation_mode": "postmatch_refetch_research",
    }

    def save():
        manifest["updated_at"] = datetime.now().isoformat()
        manifest["counts"] = dict(Counter(r["status"] for r in records))
        manifest["original_sources_unchanged"] = (
            sha(args.inputs) == inputs_hash
            and all(sha(Path(p)) == h for p, h in source_hashes.items()))
        if not manifest["original_sources_unchanged"]:
            raise ValueError("Original evidence changed during refetch")
        temporary = args.output / "fetch_manifest.tmp"
        temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
        temporary.replace(args.output / "fetch_manifest.json")

    for item in records:
        r = item["record"]
        directory = raw / str(r["external_match_id"])
        directory.mkdir(exist_ok=True)
        existing = sorted(directory.glob("*.json"))
        if existing:
            item.update(audit(existing[-1], r))
        elif r["match_id"] in seeds:
            seed = seeds[r["match_id"]]
            if seed["status"] == "complete":
                path = Path(seed["path"])
                if not path.is_absolute():
                    path = ROOT / path
                if sha(path) != seed["sha256"]:
                    raise ValueError("Seed raw snapshot changed")
                item.update(audit(path, r), seeded_from=str(args.seed_manifest.resolve()))
    save()
    for item in sorted(records, key=lambda i: (i["record"]["date"], i["record"]["match_id"])):
        if item["status"] == "complete":
            continue
        r = item["record"]
        directory = raw / str(r["external_match_id"])
        bootstrap = (
            "import sys;sys.path.insert(0,sys.argv.pop(1));"
            "import okooo_save_snapshot as s;s.OUZHI_RETRY_WAITS=[];"
            "s._run_with_verification_reentry=lambda runner,cf,sp:runner(cf,sp);"
            "native_popen=s.subprocess.Popen;"
            "s.subprocess.Popen=lambda cmd,*a,**kw:native_popen("
            "cmd+['--disable-crashpad-for-testing'] "
            "if isinstance(cmd,list) and 'Chrome' in cmd[0] else cmd,*a,**kw);"
            "s.main()")
        cmd = [
            sys.executable, "-B", "-c", bootstrap, str(ROOT),
            "--driver", "local-chrome", "--league", LEAGUE_CN[r["league"]],
            "--team1", r["home"], "--team2", r["away"],
            "--date", r["date"], "--time", r.get("match_time", ""),
            "--match-id", str(r["external_match_id"]), "--out-dir", str(directory),
            "--no-league-subdir", "--no-odds-fresh-session"]
        item["command"] = cmd[5:]
        print("FETCH", r["external_match_id"], r["date"], r["home"], r["away"], flush=True)
        before = set(directory.glob("*.json"))
        try:
            result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                                    timeout=args.timeout)
            item["returncode"] = result.returncode
            item["stderr_excerpt"] = result.stderr[-2000:]
            item["stdout_excerpt"] = result.stdout[-1500:]
        except subprocess.TimeoutExpired:
            item.update(status="fetch_failed", error="fetch_timeout")
        created = sorted(set(directory.glob("*.json")) - before)
        if created:
            item.update(audit(created[-1], r))
        else:
            item.update(status="fetch_failed", error="no_fresh_snapshot_returned")
        save()
        print("RESULT", r["external_match_id"], item["status"], manifest["counts"], flush=True)
        if item["status"] == "verification_required":
            manifest["stop_reason"] = "human_verification_required"
            save()
            break
    print(json.dumps(manifest["counts"], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
