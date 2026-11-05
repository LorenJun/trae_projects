"""Build replay inputs only from a refetched batch; never backfill missing prices."""
import argparse
import copy
from datetime import datetime
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.market_quality import assess_full_real_market
from okooo_live_snapshot import extract_current_odds


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-inputs", type=Path, required=True)
    parser.add_argument("--fetch-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-partial-research", action="store_true")
    args = parser.parse_args()
    manifest = json.loads(args.fetch_manifest.read_text())
    if sha(args.original_inputs) != manifest["inputs_sha256"]:
        raise ValueError("Original cohort fingerprint does not match")
    if not args.allow_partial_research and any(
            r["status"] not in ("complete", "partial", "fetch_failed", "identity_mismatch")
            for r in manifest["matches"]):
        raise ValueError("Refetch batch incomplete or requires human verification")
    with gzip.open(args.original_inputs, "rt") as stream:
        inputs = copy.deepcopy(json.load(stream))
    index = {r["record"]["match_id"]: r for r in manifest["matches"]}
    hashes, changed, counts = {}, 0, {}
    for job in inputs["jobs"]:
        record = job["record"]
        item = index[record["match_id"]]
        counts[item["status"]] = counts.get(item["status"], 0) + 1
        market = {}
        source = ""
        if item.get("path") and item["status"] in ("complete", "partial"):
            path = Path(item["path"])
            if not path.is_absolute():
                path = ROOT / path
            path = path.resolve()
            if not path.is_relative_to(ROOT.parent) or sha(path) != item["sha256"]:
                raise ValueError("Refetched raw fingerprint mismatch")
            source = str(path.relative_to(ROOT.parent))
            hashes[source] = item["sha256"]
            snapshot = json.loads(path.read_text())
            market = extract_current_odds(snapshot)
            # Postmatch lineups are future information, not historical team context.
            market.pop("阵容", None)
            job["original_record"] = copy.deepcopy(record)
            record.update(source=source, source_sha256=item["sha256"],
                          captured_at=snapshot.get("captured_at"), prematch_capture=False,
                          identity_date_alignment=bool(item.get("independent_identity_verified")))
        changed += bool(market) and market != job["after"]
        job["before"] = {}
        job["after"] = market
        record["after_gate"] = assess_full_real_market(market)
        record["refetch_status"] = item["status"]
        if not source:
            record.update(source="", source_sha256="", captured_at=None, prematch_capture=False)
        job["refetch_evidence"] = {
            "request_metadata_matches": item.get("request_metadata_matches", False),
            "independent_identity_verified": item.get("independent_identity_verified", False),
            "prematch_training_eligible": False,
        }
    hashes[str(args.fetch_manifest.resolve().relative_to(ROOT.parent))] = sha(args.fetch_manifest)
    refetched_n = sum(bool(j["after"]) for j in inputs["jobs"])
    inputs["input_provenance"] = {
        "evaluation_mode": "postmatch_refetch_research",
        "generated_at": datetime.now().isoformat(),
        "original_inputs_sha256": sha(args.original_inputs),
        "fetch_manifest": str(args.fetch_manifest.resolve().relative_to(ROOT.parent)),
        "fetch_manifest_sha256": sha(args.fetch_manifest),
        "cohort_n": len(inputs["jobs"]), "fetch_counts": counts,
        "refetched_n": refetched_n, "changed_market_inputs_n": changed,
        "missing_refetch_blocked_n": len(inputs["jobs"]) - refetched_n,
        "raw_source_hashes": hashes, "old_price_fallback_n": 0,
        "postmatch_lineups_excluded": True,
        "production_training_unchanged": True,
        "partial_research": args.allow_partial_research,
    }
    inputs["no_current_historical_prices"] = False
    inputs["classification"] = "postmatch_refetch_research"
    if args.output.exists():
        raise ValueError("Choose a new input path; prior evidence is immutable")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(args.output, "wt") as stream:
        json.dump(inputs, stream, ensure_ascii=False)
    print(json.dumps(inputs["input_provenance"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
