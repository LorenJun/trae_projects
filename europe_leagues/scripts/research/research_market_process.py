"""Audit real prematch time points; optionally freeze a future observation receipt."""
import argparse
from collections import Counter, defaultdict
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from domain.market_process import freeze_process, observe_process
from domain.market_quality import assess_full_real_market
from domain.prediction_evidence import parse_time
from storage.revisions import RevisionRepository


def inventory(base_dir, training_path):
    targets = json.loads(training_path.read_text())
    wanted = {str(r["market_snapshot"]["match_id"]): r for r in targets}
    if len(wanted) != len(targets):
        raise ValueError("process_target_id_duplicate")
    repository = RevisionRepository(base_dir)
    raw = repository.list_records("raw_market_capture")
    source_counts, file_groups, file_evidence = Counter(), defaultdict(set), []
    for path in sorted((base_dir / ".okooo-scraper/snapshots").rglob("*.json")):
        source = json.loads(path.read_text())
        mid = str(source.get("match_id"))
        if mid not in wanted:
            continue
        target = wanted[mid]
        clock = parse_time(source.get("captured_at"))
        kickoff = parse_time(target["kickoff"])
        cutoff = parse_time(target["market_snapshot"]["captured_at"])
        reason = ("post_kickoff_or_time_missing" if not clock or clock >= kickoff else
                  "after_reference_snapshot" if clock > cutoff else
                  "three_market_quality_failure" if not assess_full_real_market(source)["passed"] else
                  "unsealed_file_candidate")
        source_counts[reason] += 1
        if reason == "unsealed_file_candidate":
            file_groups[mid].add(clock.isoformat())
        file_evidence.append({"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                              "match_id": mid, "captured_at": source.get("captured_at"), "reason": reason})
    rows = []
    for target in targets:
        kickoff = parse_time(target["kickoff"])
        # An upper-bound inventory clock, explicitly NOT an actual inference time.
        upper = observe_process(repository, target, as_of=(kickoff - timedelta(microseconds=1)).isoformat())
        reference = observe_process(repository, target, as_of=target["market_snapshot"]["captured_at"])
        rows.append({"id": target["id"], "league": target["league"], "date": target["date"],
                     "label": target["label"], "maximum_prematch_inventory": upper,
                     "reference_capture_cutoff": reference})
    multi = [{"match_id": mid, "times": sorted(times), "immutable_prematch_registration_proven": False}
             for mid, times in sorted(file_groups.items()) if len(times) >= 2]
    rejection_counts = Counter(error for row in rows
        for point in row["maximum_prematch_inventory"]["rejected"] for error in point["errors"])
    summary = {
        "target_matches": len(targets), "raw_market_records": len(raw),
        "raw_records_matching_targets": sum(r["entity"] in wanted for r in raw),
        "file_counts": dict(source_counts), "unsealed_multitime_matches": len(multi),
        "maximum_prematch_multitime_matches": sum(
            len(r["maximum_prematch_inventory"]["points"]) >= 2 for r in rows),
        "maximum_prematch_feature_ready_matches": sum(
            r["maximum_prematch_inventory"]["available"] for r in rows),
        "reference_cutoff_feature_ready_matches": sum(
            r["reference_capture_cutoff"]["available"] for r in rows),
        "three_point_matches": sum(len(r["maximum_prematch_inventory"]["points"]) >= 3 for r in rows),
        "rejection_counts": dict(rejection_counts),
    }
    receipts = []
    for record in repository.list_records("league_market_inference_receipt"):
        payload = record["payload"]
        inputs, calculated = payload["inputs"], payload["calculated"]
        target = {**calculated["target"], "market_snapshot": inputs["snapshot"]}
        result = observe_process(repository, target, as_of=inputs["as_of"])
        receipts.append({"receipt_id": record["record_id"], "receipt_hash": record["payload_hash"],
                         "target_id": target["id"], "league": target["league"],
                         "date": target["date"], "as_of": inputs["as_of"],
                         "receipt_recorded_before_kickoff":
                             parse_time(record["recorded_at"]) < parse_time(target["kickoff"]),
                         "process": result, "model_recalculation_passed": False})
    summary.update(actual_inference_receipts=len(receipts),
                   actual_inference_unique_targets=len({r["target_id"] for r in receipts}),
                   process_available_at_inference_receipts=sum(r["process"]["available"] for r in receipts),
                   process_available_at_inference_targets=len(
                       {r["target_id"] for r in receipts if r["process"]["available"]}),
                   process_three_point_inference_receipts=sum(
                       len(r["process"]["points"]) >= 3 for r in receipts))
    return {"schema": "market_process_inventory_v1", "summary": summary, "rows": rows,
            "actual_inference_receipts": receipts,
            "file_evidence": file_evidence, "unsealed_multitime_candidates": multi,
            "experiment_status": "insufficient_bound_prematch_process_samples",
            "nll_delta": None, "brier_delta": None, "top1_delta": None,
            "top2_delta": None, "cost_delta": None,
            "actual_inference_time_proven": False, "production_qualified": False,
            "accuracy_improvement_claimed": False, "production_activation": False,
            "source_sha256": {str(training_path): hashlib.sha256(training_path.read_bytes()).hexdigest()},
            "clock_note": "maximum_prematch_inventory uses kickoff minus one microsecond only to bound "
                          "available observations; it is not a real prediction or frozen inference time"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=ROOT)
    parser.add_argument("--training", type=Path, default=ROOT.parent /
                        "fotmob_market_score_verified_2026-11-02/training_rows.json")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--freeze-target", type=Path,
                        help="Future target JSON; reads prior captures and freezes at the actual clock")
    args = parser.parse_args()
    if args.freeze_target:
        result = freeze_process(args.base_dir, json.loads(args.freeze_target.read_text()))
    else:
        if not args.output or args.output.exists() or not args.output.parent.is_dir():
            parser.error("--output must be a new file under an existing directory")
        result = inventory(args.base_dir, args.training)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result.get("summary", result), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
