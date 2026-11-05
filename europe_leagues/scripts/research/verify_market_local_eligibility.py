"""独立标量复算141全部目标的权重资格，不读取141预测成绩。"""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import math
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_market_local_weights import independent_weights
from scripts.research.research_state_exposure import WORK, hashes_readback


def execute():
    paths = [WORK/"change_direction_round139_2026-11-01/features.json",
        WORK/"change_direction_round140_2026-11-01/predictions.json",
        Path(__file__).resolve(), ROOT/"scripts/research/research_market_local_weights.py"]
    features, targets = load(paths[0]), load(paths[1])
    assert len(features) == 1433 and len(targets) == 258
    detail = {}
    for bandwidth in (.5, 1.):
        rows = {}
        for target in targets:
            past = [r for r in features if r["league"] == target["league"] and r["date"] < target["date"]]
            assert past and not any(r["id"] == target["id"] for r in past)
            raw, distances, kernels, ess = independent_weights(past, target, bandwidth)
            reasons = (["fewer_than30_rows"] if len(past) < 30 else [])+(
                ["missing_class"] if {r["label"] for r in past} != {0, 1, 2} else [])+(
                ["effective_sample_size_below30"] if ess < 30 else [])
            rows[target["id"]] = {"date": target["date"], "league": target["league"],
                "training_ids": [r["id"] for r in past], "raw_rows": len(past),
                "ess": ess, "cold_reasons": reasons,
                "class_weight": {str(c): math.fsum(v for r, v in zip(past, raw)
                    if r["label"] == c) for c in range(3)},
                "kernel_range": [min(kernels), max(kernels)]}
        detail[str(bandwidth)] = {"targets": rows,
            "learned": sum(not r["cold_reasons"] for r in rows.values()),
            "ess_range": [min(r["ess"] for r in rows.values()), max(r["ess"] for r in rows.values())],
            "raw_rows_range": [min(r["raw_rows"] for r in rows.values()),
                max(r["raw_rows"] for r in rows.values())]}
    hashes = {str(p): digest(p) for p in paths}
    hashes_readback(hashes)
    path = WORK/"change_direction_round141_independent_eligibility_2026-11-01.json"
    assert not path.exists()
    save(path, {"status": "PASS_INDEPENDENT_ELIGIBILITY_ONLY",
        "no_round141_predictions_read": True, "target_denominator": 258,
        "target_kernel_calls": 516, "by_bandwidth": detail, "source_hashes": hashes})
    for h, d in detail.items():
        print("INDEPENDENT141_ELIGIBILITY", h, d["learned"], d["ess_range"], d["raw_rows_range"], flush=True)


if __name__ == "__main__":
    execute()
