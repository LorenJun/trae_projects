"""固定历史候选顺序敏感性诊断；不是完整流水线重跑或上线验收。"""
import argparse
from collections import Counter
from copy import deepcopy
import gzip
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.adjustment_ledger import AdjustmentLedger
from storage.revisions import digest


def diagnose(snapshot, *, seed):
    baseline = snapshot["baseline"]
    entries = [item for item in snapshot.get("entries") or [] if isinstance(item.get("candidate"), dict)]
    permutations = [list(range(len(entries))), list(reversed(range(len(entries))))]
    for number in range(4):
        order = list(range(len(entries)))
        random.Random(digest([seed, number])).shuffle(order)
        permutations.append(order)
    outcomes, probability_hashes, reasons = [], [], Counter()
    for order in permutations:
        ledger = AdjustmentLedger(baseline, migration_budget=snapshot["migration_budget"])
        for index in order:
            item = entries[index]
            _, verdict = ledger.apply(
                stage=item["stage"], source_group=item["source_group"],
                candidate=deepcopy(item["candidate"]), evidence=item.get("evidence"),
                independent=item.get("independent", False),
                allow_flip=item.get("reason") != "flip_not_authorized")
            reasons[verdict["reason"]] += 1
        outcomes.append(ledger.decision_top)
        probability_hashes.append(digest(ledger._rounded(ledger.current)))
    return {"candidate_count": len(entries), "orders": len(permutations),
            "unique_probability_versions": len(set(probability_hashes)),
            "unique_directions": sorted(set(outcomes)),
            "direction_sensitive": len(set(outcomes)) > 1, "reasons": dict(reasons)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    files = sorted(Path(args.source).glob("latest_*.json.gz"))
    if not files:
        raise ValueError("fixed_candidate_sources_missing")
    leagues, source_hashes = {}, {}
    for path in files:
        raw = path.read_bytes()
        source_hashes[path.name] = __import__("hashlib").sha256(raw).hexdigest()
        payload = json.loads(gzip.decompress(raw))
        results, skipped = [], Counter()
        for row in payload.get("matches") or []:
            record = row.get("record") or {}
            arm = (row.get("arms") or {}).get("after") or {}
            snapshot = (arm.get("context_audit") or {}).get("adjustment_ledger")
            if not snapshot:
                skipped["ledger_missing"] += 1
                continue
            results.append({"match_id": record["match_id"],
                            "match_date": record["date"],
                            **diagnose(snapshot, seed=record["match_id"])})
        leagues[path.stem.removesuffix(".json").removeprefix("latest_")] = {
            "sample_count": len(results),
            "direction_sensitive": sum(item["direction_sensitive"] for item in results),
            "probability_sensitive": sum(item["unique_probability_versions"] > 1 for item in results),
            "skipped": dict(skipped), "matches": results}
    report = {"mode": "POSTHOC_EXPLORATION", "deployment_authorized": False,
              "source_hashes": source_hashes, "leagues": leagues,
              "scope": "fixed_absolute_candidates_at_ledger_baseline",
              "limitations": ["does_not_recompute_upstream_features",
                             "does_not_preserve_all_stage_specific_locks",
                             "not_a_champion_challenger_metric_or_live_acceptance",
                             "historical_retrieval_does_not_prove_prematch_availability"]}
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({league: {key: value for key, value in item.items() if key != "matches"}
                      for league, item in leagues.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
