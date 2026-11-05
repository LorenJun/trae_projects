"""独立核对修复队列的冻结指纹、原始绑定、全折时间隔离和三盘统计。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.direction_market_cohort import binding_for, frozen_bindings
from domain.market_quality import assess_full_real_market
from scripts.research_draw_season_transfer import dump


def verify(output, *, base_dir=ROOT):
    output = Path(output)
    hashes = json.loads((output/"source_hashes.json").read_text())
    for original, digest in hashes.items():
        path = Path(original)
        frozen = output/"sources"/(digest+path.suffix)
        if any(hashlib.sha256(p.read_bytes()).hexdigest() != digest for p in (path, frozen)):
            raise ValueError("direction_cohort_frozen_hash_changed:"+original)
    rows = json.loads((output/"predictions.json").read_text())
    bindings = frozen_bindings(base_dir)
    if len(rows) != 260 or len({r["id"] for r in rows}) != 260:
        raise ValueError("direction_cohort_denominator_changed")
    source = next(Path(p) for p in hashes if p.endswith("direction_grouped_shrink_2026-10-31/predictions.json"))
    originals = {r["id"]: r for r in json.loads(source.read_text())}
    package_path = source.parent/"packages.json"
    packages = json.loads(package_path.read_text())
    training_path = Path(base_dir).parent/"direction_formal_training_2026-10-31/training_rows.json"
    training = {r["id"]: r for r in json.loads(training_path.read_text())}
    for package in packages:
        for arm in ("no_interaction", "stronger_ridge", "grouped_shrink"):
            for identity in package["models"][arm]["training_ids"]:
                observation = training[identity]
                if observation["date"] >= package["date"] or observation["league"] != package["league"]:
                    raise ValueError("direction_cohort_fold_leakage")
    for row in rows:
        original = originals[row["id"]]
        if row["probabilities"] != original["probabilities"] or (
                row["direction_features"] != original["direction_features"]
                or row["common_comparison_market_passed"] != original["market_passed"]):
            raise ValueError("direction_cohort_prediction_mutated")
        binding = row["market_binding"]
        if row["original_own_market_passed"]:
            if binding != binding_for(original, bindings):
                raise ValueError("direction_cohort_original_binding_changed")
        else:
            path = Path(binding["repaired_snapshot"])
            if hashlib.sha256(path.read_bytes()).hexdigest() != binding["repaired_snapshot_sha256"]:
                raise ValueError("direction_cohort_repaired_snapshot_changed")
            snapshot = json.loads(path.read_text())
            if assess_full_real_market(snapshot) != binding["gate"]:
                raise ValueError("direction_cohort_three_market_gate_changed")
            if binding["passed"]:
                if binding["latest_conflicts"] or not binding["identity_passed"] or not binding["gate"]["passed"]:
                    raise ValueError("direction_cohort_conflict_admitted")
                evidence = [x for x in binding["schedule_evidence"] if x["target_fields_agree"]]
                if not evidence and len(binding.get("sot_evidence", [])) != 1:
                    raise ValueError("direction_cohort_identity_evidence_missing")
                euro = snapshot["欧赔"]["final"]
                inverse = [1/float(euro[key]) for key in ("home", "draw", "away")]
                if max(abs(a-b) for a, b in zip(binding["market_prob"],
                                               [p/sum(inverse) for p in inverse])) > 1e-12:
                    raise ValueError("direction_cohort_market_probability_changed")
        if row["market_passed"] != binding["passed"]:
            raise ValueError("direction_cohort_binding_flag_changed")
    eligible = [r for r in rows if r["market_passed"]]
    probabilities = lambda r: r["probabilities"]["stronger_ridge"]
    hits = sum(max(range(3), key=lambda i: probabilities(r)[i]) == r["label"] for r in eligible)
    nll = -sum(math.log(probabilities(r)[r["label"]]) for r in eligible)/len(eligible)
    brier = sum(sum((p-int(i == r["label"]))**2 for i, p in enumerate(probabilities(r)))
                for r in eligible)/len(eligible)
    summary = json.loads((output/"summary.json").read_text())
    metrics = summary["own_metrics"]["stronger_ridge"]
    if (metrics["top1_hits"] != hits or metrics["sample_count"] != len(eligible)
            or metrics["nll"] != round(nll, 6) or metrics["brier"] != round(brier, 6)):
        raise ValueError("direction_cohort_independent_metrics_changed")
    report = {"status": "PASS", "rows": len(rows), "three_market_rows": len(eligible),
              "source_files": len(hashes), "folds": len(packages), "top1_hits": hits,
              "nll": round(nll, 6), "brier": round(brier, 6),
              "time_leakage_violations": 0, "predictions_unchanged": True,
              "blocked_ids": [r["id"] for r in rows if not r["market_passed"]]}
    dump(output/"independent_verification.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.output), ensure_ascii=False, indent=2))
