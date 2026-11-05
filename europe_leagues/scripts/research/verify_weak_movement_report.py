"""独立逐场标量核验和按比赛日聚类的概率损失区间；汇总两轮弱优势实验。"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

import numpy as np


def read(p):
    return json.loads(Path(p).read_text())


def top(p):
    return max(range(3), key=p.__getitem__)


def scalar(rows, name):
    n = len(rows)
    if not n:
        return {"rows": 0}
    return {"rows": n, "hits": sum(top(r["arms"][name]) == r["label"] for r in rows),
            "nll": sum(-math.log(r["arms"][name][r["label"]]) for r in rows)/n,
            "brier": sum(sum((v-int(k == r["label"]))**2
                            for k, v in enumerate(r["arms"][name])) for r in rows)/n}


def interval(rows, name):
    dates = sorted({r["date"] for r in rows})
    count, nll, brier = [], [], []
    for day in dates:
        subset = [r for r in rows if r["date"] == day]
        count.append(len(subset))
        nll.append(sum(math.log(r["arms"]["base"][r["label"]])-
                       math.log(r["arms"][name][r["label"]]) for r in subset))
        brier.append(sum(sum((v-int(k == r["label"]))**2 for k, v in enumerate(r["arms"][name]))-
                         sum((v-int(k == r["label"]))**2 for k, v in enumerate(r["arms"]["base"]))
                         for r in subset))
    rng = np.random.default_rng(20261102)
    sampled = rng.integers(0, len(dates), (5000, len(dates)))
    denom = np.array(count)[sampled].sum(1)
    return {"dates": len(dates), "iterations": 5000,
            "candidate_minus_baseline_NLL": float(sum(nll)/sum(count)),
            "NLL_date_cluster95": np.quantile(np.array(nll)[sampled].sum(1)/denom, [.025, .975]).tolist(),
            "candidate_minus_baseline_Brier": float(sum(brier)/sum(count)),
            "Brier_date_cluster95": np.quantile(np.array(brier)[sampled].sum(1)/denom, [.025, .975]).tolist()}


def main(work):
    first = work/"weak_movement_league_state_2026-11-02"
    focused = work/"weak_movement_focus_2026-11-02"
    result = {"stages": {}, "method": {"interval_unit": "Beijing_date", "iterations": 5000,
                                      "seed": 20261102, "untouched_holdout": False}}
    for name, directory in (("initial", first), ("focused", focused)):
        if read(directory/"verification.json")["status"] != "PASS":
            raise ValueError("model_verification_required")
        for filename, expected in read(directory/"manifest.json")["files"].items():
            assert hashlib.sha256((directory/filename).read_bytes()).hexdigest() == expected
        rows = read(directory/"predictions.json")
        summary = read(directory/"summary.json")
        assert len(rows) == len({r["id"] for r in rows}) == 257
        for key, subset in (
            ("full257", rows), ("admitted_market", [r for r in rows if r["admitted"]]),
            ("weak_all", [r for r in rows if r["weak"]]),
            ("weak_admitted", [r for r in rows if r["weak"] and r["admitted"]]),
            ("switch_all", [r for r in rows if r["initial_final_switch"]])):
            for arm, expected in summary[key].items():
                actual = scalar(subset, arm)
                assert actual["rows"] == expected["rows"]
                if subset:
                    assert actual["hits"] == expected["hits"]
                    assert abs(actual["nll"]-expected["nll"]) < 1e-12
                    assert abs(actual["brier"]-expected["brier"]) < 1e-12
        result["stages"][name] = {
            "candidate_intervals": {arm: interval(rows, arm) for arm in rows[0]["arms"] if arm != "base"},
            "switch_execution": {arm: dict(Counter(r["modes"][arm]["reason"] for r in rows
                                                  if r["initial_final_switch"]))
                                 for arm in rows[0]["modes"]},
            "league_execution": {league: {
                arm: dict(Counter(r["modes"][arm]["reason"] for r in rows if r["league"] == league and r["weak"]))
                for arm in rows[0]["modes"]} for league in sorted({r["league"] for r in rows})},
            "selection": dict(Counter(r["selected"] for r in rows)),
            "true_weak_draws": sum(r["weak"] and r["label"] == 1 for r in rows),
        }
    result["status"] = "PASS"
    path = focused/"report_verification.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)+"\n")
    print(json.dumps({"status": "PASS",
        "weighted_twohead": result["stages"]["focused"]["candidate_intervals"]["weighted_twohead_l2_1"],
        "switch_execution_initial": result["stages"]["initial"]["switch_execution"]["joint_league_l2_1"],
        "switch_execution_focused": result["stages"]["focused"]["switch_execution"]["weighted_twohead_l2_1"],
        "weak_true_draws": result["stages"]["focused"]["true_weak_draws"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path(__file__).resolve().parents[3])
    main(parser.parse_args().workspace)
