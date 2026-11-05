"""第145轮三类排序的整日配对bootstrap；只作描述性风险诊断。"""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback


def weighted_pair_auc(rows, name, outcome, weights):
    positive = [i for i, r in enumerate(rows) if r["label"] == outcome and weights[i]]
    negative = [i for i, r in enumerate(rows) if r["label"] != outcome and weights[i]]
    denominator = math.fsum(weights[i] for i in positive)*math.fsum(weights[i] for i in negative)
    if not denominator:
        return None
    result = math.fsum(weights[i]*weights[j]*(
        1. if rows[i]["arms"][name][outcome] > rows[j]["arms"][name][outcome] else
        .5 if rows[i]["arms"][name][outcome] == rows[j]["arms"][name][outcome] else 0.)
        for i in positive for j in negative)/denominator
    return result


def score_counts(rows, name, outcome, days):
    scores = sorted({r["arms"][name][outcome] for r in rows})
    si, di = {q: i for i, q in enumerate(scores)}, {q: i for i, q in enumerate(days)}
    positive, negative = np.zeros((len(days), len(scores))), np.zeros((len(days), len(scores)))
    for r in rows:
        matrix = positive if r["label"] == outcome else negative
        matrix[di[r["date"]], si[r["arms"][name][outcome]]] += 1
    return positive, negative


def weighted_roc(weights, positive, negative):
    p, n = weights@positive, weights@negative
    denominator = p.sum(axis=1)*n.sum(axis=1)
    numerator = (p*(np.cumsum(n, axis=1)-.5*n)).sum(axis=1)
    return np.divide(numerator, denominator, out=np.full(len(weights), np.nan),
                     where=denominator > 0)


def execute():
    final_path = WORK/"change_direction_round145_final_audit_2026-11-01.json"
    final = load(final_path)
    assert final["status"] == "PASS_FINAL_READBACK" and final["full_target_denominator"] == 258
    hashes = dict(final["source_hashes"])
    hashes_readback(hashes)
    folder = WORK/"change_direction_round145_2026-11-01"
    rows, folds = load(folder/"predictions.json"), load(folder/"folds.json")
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    models = list(folds[0]["schemes"])
    names = ["market", "round94_best"]
    for name in models:
        names += [name, name+"_market25", name+"_round94_25",
                  name.replace("market_earlystop145_", "market_tree143_")]
    assert len(names) == len(set(names)) == 18
    days = sorted({r["date"] for r in rows})
    assert len(days) == 31
    rng = np.random.default_rng(14501)
    draws = rng.integers(0, len(days), size=(10000, len(days)))
    multiplicities = np.zeros((10000, len(days)))
    for j, draw in enumerate(draws):
        multiplicities[j] = np.bincount(draw, minlength=len(days))
    points, samples, scalar_checks, max_error = {}, {}, 0, 0.
    day_index = {q: i for i, q in enumerate(days)}
    for name in names:
        points[name], samples[name] = {}, {}
        for outcome in range(3):
            positive, negative = score_counts(rows, name, outcome, days)
            point = weighted_roc(np.ones((1, len(days))), positive, negative)[0]
            check = weighted_pair_auc(rows, name, outcome, [1.]*258)
            assert abs(point-check) < 1e-12
            values = np.concatenate([weighted_roc(multiplicities[start:start+500], positive, negative)
                                     for start in range(0, 10000, 500)])
            for j in range(20):
                weights = [multiplicities[j, day_index[r["date"]]] for r in rows]
                check = weighted_pair_auc(rows, name, outcome, weights)
                if check is None:
                    assert np.isnan(values[j])
                else:
                    error = abs(check-values[j])
                    assert error < 1e-12
                    max_error = max(max_error, error)
                scalar_checks += 1
            points[name][str(outcome)], samples[name][str(outcome)] = float(point), values
        print("RANKING145_BOOTSTRAP", name, flush=True)
    results = {}
    for name in names:
        results[name] = {}
        for outcome in range(3):
            key = str(outcome)
            values = samples[name][key]
            finite = np.isfinite(values)
            delta = values-samples["market"][key]
            result = {"auc": points[name][key], "valid_bootstrap_repetitions": int(finite.sum()),
                      "invalid_bootstrap_repetitions": int((~finite).sum()),
                      "auc_percentile95": np.quantile(values[finite], [.025, .975]).tolist(),
                      "paired_delta_vs_market": points[name][key]-points["market"][key],
                      "paired_delta_vs_market_percentile95": np.quantile(
                          delta[np.isfinite(delta)], [.025, .975]).tolist()}
            if name in models:
                control = name.replace("market_earlystop145_", "market_tree143_")
                delta = values-samples[control][key]
                result.update(matched_fixed80_control=control,
                              paired_delta_vs_fixed80=points[name][key]-points[control][key],
                              paired_delta_vs_fixed80_percentile95=np.quantile(
                                  delta[np.isfinite(delta)], [.025, .975]).tolist())
            results[name][key] = result
    lines = ["# 第145轮：三类排序整日风险区间", "",
             "完整258场、31个北京比赛日，以同一组整日重采样对所有18项方案和三类结果配对。"
             "10000次，固定种子14501；不删目标、不选阈值、不改变预测。",
             "区间为描述性bootstrap，未校正反复研究同一队列的选择偏差；"
             "AUC排序改善不等于Top1或线上有效性。",
             "", "| 模型 | 结果 | AUC | 对盘口差值 | 差值95%区间 |",
             "|---|---|---:|---:|---|"]
    for name in ["market", "round94_best"]+models:
        for c, label in enumerate(("主胜", "平局", "客胜")):
            q = results[name][str(c)]
            low, high = q["paired_delta_vs_market_percentile95"]
            lines.append(f"| {name} | {label} | {q['auc']:.6f} | "
                         f"{q['paired_delta_vs_market']:.6f} | {low:.6f}至{high:.6f} |")
    lines += ["", "| 新模型 | 结果 | 对同设计固定80轮差值 | 差值95%区间 |",
              "|---|---|---:|---|"]
    for name in models:
        for c, label in enumerate(("主胜", "平局", "客胜")):
            q = results[name][str(c)]
            low, high = q["paired_delta_vs_fixed80_percentile95"]
            lines.append(f"| {name} | {label} | {q['paired_delta_vs_fixed80']:.6f} | "
                         f"{low:.6f}至{high:.6f} |")
    lines += ["", f"{scalar_checks}组独立带整日重数的正负样本对复算，与ROC积分最大误差"
              f"{max_error:.3g}。全部18项×3结果的区间与无效重采样数见JSON。", ""]
    stem = WORK/"change_direction_round145_ranking_risk_2026-11-01"
    report, output = stem.with_suffix(".md"), stem.with_suffix(".json")
    assert not report.exists() and not output.exists()
    hashes.update({str(p): digest(p) for p in (Path(__file__).resolve(), final_path)})
    hashes_readback(hashes)
    report.write_text("\n".join(lines))
    assert report.read_text() == "\n".join(lines)
    hashes[str(report)] = digest(report)
    save(output, {"status": "PASS_DESCRIPTIVE_DAY_BOOTSTRAP", "full_target_denominator": 258,
                  "beijing_days": 31, "repetitions": 10000, "seed": 14501,
                  "scalar_weighted_pair_checks": scalar_checks, "max_scalar_auc_error": max_error,
                  "results": results, "source_hashes": hashes,
                  "selection_bias_corrected": False, "production_activation": False})
    hashes_readback(hashes)
    print("RANKING145_RISK_PASS", scalar_checks, max_error, flush=True)


if __name__ == "__main__":
    execute()
