"""固定胜平负边际的比分与亚洲大小球联合分布研究；不修改自动路由。"""
import argparse
from collections import Counter
import copy
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import brentq, bisect
from scipy.special import gammaln, logsumexp
from domain import league_score_runtime as score
from domain.totals_settlement import settle_totals
from scripts.research import research_league_totals_water as water

GRID = 50
H, A = np.meshgrid(np.arange(GRID + 1), np.arange(GRID + 1), indexing="ij")
T = (H + A).ravel()
O = np.where(H > A, 0, np.where(H == A, 1, 2)).ravel()
ARMS = ("baseline", "implied_mean_joint", "fixed_water_joint", "prior_water_joint")
POLICY = {
    "schema": "joint_score_totals_fixed_direction_research_v1",
    "target_queue": "verified_250_prekickoff_markets_from_257_direction_score_queue",
    "first_stage_league": "la_liga",
    "direction": "fixed_recommended_143_of_257_OOF_probabilities",
    "projection": "minimum_KL_with_fixed_1X2_and_expected_total_constraint",
    "totals": "settlement_probabilities_and_price_returns_from_same_score_matrix",
    "arms": ARMS,
    "water": "actual_prior_day_fitted_same_line_water_and_stored_prior_selector",
    "selector": "prior_30_rows_both_date_halves_score_and_totals_nonworse",
    "historical_research": True, "untouched_holdout": False,
    "production_activation": False, "postmatch_facts_not_backdated": True,
}


def read(path):
    return json.loads(Path(path).read_text())


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def base_matrix(model, features, p):
    projected = score.project(model, features, p)
    h, a = projected["goal_intensities"].values()
    logq = (-h + H * math.log(h) - gammaln(H + 1)
            - a + A * math.log(a) - gammaln(A + 1)).ravel()
    q = np.empty_like(logq)
    for i in range(3):
        mask = O == i
        q[mask] = np.exp(logq[mask] - logsumexp(logq[mask])) * p[i]
    return q


def project(q, p, target, independent=False):
    if target <= 1 - p[1] or target >= GRID:
        raise ValueError("joint_expected_total_constraint_infeasible")
    logq = np.log(q)
    def matrix(beta):
        z = logq + beta * T
        r = np.empty_like(q)
        for i in range(3):
            mask = O == i
            r[mask] = np.exp(z[mask] - logsumexp(z[mask])) * p[i]
        return r
    objective = lambda beta: float(matrix(beta) @ T) - target
    beta = (bisect if independent else brentq)(objective, -15, 15, xtol=1e-12)
    result = matrix(beta)
    if abs(float(result @ T) - target) > 1e-9:
        raise ValueError("joint_mean_constraint_conflict")
    if max(abs(float(result[O == i].sum()) - p[i]) for i in range(3)) > 1e-12:
        raise ValueError("joint_direction_marginal_conflict")
    return result


def evaluate(q, row, p):
    actual = row["goals"][0] * (GRID + 1) + row["goals"][1]
    # Match the selected score recipe's deterministic string tie ordering.
    order = sorted(range(len(q)), key=lambda k: (-q[k], f"{k//(GRID+1)}-{k%(GRID+1)}"))
    top = order[:3]
    line = row["line"]
    parts = [line - .25, line + .25] if round(line * 4) % 2 else [line]
    units = np.mean([np.sign(T - part) for part in parts], axis=0)
    wins = float(q @ np.maximum(units, 0))
    losses = float(q @ np.maximum(-units, 0))
    side = "over" if wins / (wins + losses) > .5 else "under"
    signed = units if side == "over" else -units
    labels = ("win", "half_win", "push", "half_loss", "loss")
    distribution = {k: float(q[signed == v].sum())
                    for k, v in zip(labels, (1, .5, 0, -.5, -1))}
    settlement = settle_totals(row["total"], line, side)
    actual_units = float(signed[actual])
    if actual_units != settlement["units"] or abs(sum(distribution.values()) - 1) > 1e-10:
        raise ValueError("joint_independent_settlement_conflict")
    label = settlement["label"]
    actual_p = float(q[actual])
    return {
        "scores": [[f"{k//(GRID+1)}-{k%(GRID+1)}", float(q[k])] for k in top],
        "score_hits": [int(actual in top[:k]) for k in (1, 2, 3)],
        "score_nll": -math.log(max(actual_p, 1e-30)),
        "score_brier": float(q @ q - 2 * actual_p + 1),
        "matrix_mean": float(q @ T),
        "marginal_error": max(abs(float(q[O == i].sum()) - p[i]) for i in range(3)),
        "side": side, "distribution": distribution,
        "totals_hit": int(actual_units > 0), "nonpush": int(actual_units != 0),
        "settlement": label,
        "totals_nll": -math.log(max(distribution[label], 1e-30)),
        "totals_brier": sum((distribution[k] - int(k == label)) ** 2 for k in labels),
        "net_return": max(actual_units, 0) * (row["quote"][side] - 1) + min(actual_units, 0),
    }


def metrics(rows, arm):
    values = [r["arms"][arm] for r in rows]
    n = len(values)
    nonpush = sum(v["nonpush"] for v in values)
    return {
        "rows": n, "score_hits": [sum(v["score_hits"][k] for v in values) for k in range(3)],
        "score_rates": [sum(v["score_hits"][k] for v in values) / n for k in range(3)] if n else [],
        "totals_hits": sum(v["totals_hit"] for v in values), "nonpush": nonpush,
        "totals_hit_rate": sum(v["totals_hit"] for v in values) / nonpush if nonpush else None,
        "settlements": dict(Counter(v["settlement"] for v in values)),
        **{k: math.fsum(v[k] for v in values) / n if n else None
           for k in ("score_nll", "score_brier", "totals_nll", "totals_brier", "net_return")},
    }


def choose(prior):
    if len(prior) < 30:
        return "baseline"
    dates = sorted({r["date"] for r in prior})
    middle = min(dates[1:], key=lambda d: abs(sum(r["date"] < d for r in prior) - len(prior)/2))
    halves = [[r for r in prior if r["date"] < middle], [r for r in prior if r["date"] >= middle]]
    accepted = []
    for name in ARMS[1:]:
        ok = True
        for group in [prior, *halves]:
            b, c = metrics(group, "baseline"), metrics(group, name)
            ok &= (all(x >= y for x, y in zip(c["score_hits"], b["score_hits"]))
                   and c["totals_hits"] >= b["totals_hits"]
                   and all(c[k] <= b[k] + 1e-12 for k in
                           ("score_nll", "score_brier", "totals_nll", "totals_brier"))
                   and c["net_return"] >= b["net_return"] - 1e-12)
        if ok and metrics(prior, name)["score_hits"][2] > metrics(prior, "baseline")["score_hits"][2]:
            accepted.append(name)
    return min(accepted, key=lambda k: (metrics(prior, k)["score_nll"], k)) if accepted else "baseline"


def run(work, out):
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "score": work / "score_optimized_league_candidate_2026-11-03.json",
        "direction": work / "league_data_routes_verified_2026-11-02/predictions.json",
        "market": work / "fotmob_market_score_verified_2026-11-02/training_rows.json",
        "history": work / "fotmob_direction_training_2026-11-02/training_rows.json",
        "totals": work / "league_totals_water_2026-11-03/predictions.json",
        "rows": work / "league_totals_water_2026-11-03/input_rows.json",
        "folds": work / "league_totals_water_2026-11-03/folds.json",
    }
    hashes = {str(p): sha(p) for p in [*paths.values(), Path(__file__),
                                      ROOT / "domain/league_score_runtime.py",
                                      ROOT / "domain/market_score_projection.py",
                                      ROOT / "domain/totals_settlement.py",
                                      ROOT / "domain/actuarial_calibration.py",
                                      ROOT / "scripts/research/research_league_totals_water.py"]}
    dump(out / "policy.json", POLICY | {"sources": hashes})
    data = {k: read(p) for k, p in paths.items()}
    idx = {k: {r["id"]: r for r in data[k]} for k in ("direction", "market", "totals")}
    scores = {r["id"]: r for r in data["score"]["matches"]}
    folds = {(r["league"], r["date"]): r for r in data["folds"]}
    models, baselines, max_error = {}, {}, 0.
    for r in data["market"]:
        key = r["league"], r["date"]
        if key not in models:
            models[key] = score.fit(*key, data["history"], data["market"])
        p = idx["direction"][r["id"]]["arms"]["recommended"]
        q = base_matrix(models[key], r["direction_features"], p)
        actual = r["goals"][0] * (GRID + 1) + r["goals"][1]
        reference = scores[r["id"]]["result"]
        err = abs(-math.log(float(q[actual])) - reference["nll"])
        max_error = max(max_error, err)
        if err > 1e-10:
            raise ValueError("selected_score_baseline_reproduction_conflict:" + r["id"])
        ranked = sorted(range(len(q)), key=lambda k: (-q[k], f"{k//(GRID+1)}-{k%(GRID+1)}"))[:3]
        ranked_scores = [f"{k//(GRID+1)}-{k%(GRID+1)}" for k in ranked]
        if ranked_scores != [pair[0] for pair in reference["scores"]]:
            raise ValueError("selected_score_top3_reproduction_conflict:" + r["id"])
        baselines[r["id"]] = q
    records, receipts, refit_error, projection_error = [], [], 0., 0.
    for day in sorted({r["date"] for r in data["rows"] if r["league"] == "la_liga"}):
        targets = [r for r in data["rows"] if r["league"] == "la_liga" and r["date"] == day]
        fold = folds[("la_liga", day)]
        model = fold["models"]["same_line_water"]
        rebuilt = water.fit(data["rows"], "la_liga", day, "same_line_water", True)
        training = [r for r in data["rows"] if r["league"] == "la_liga" and r["date"] < day]
        if set(model["training_ids"]) != {r["id"] for r in training}:
            raise ValueError("joint_water_training_denominator_conflict")
        poisoned = copy.deepcopy(data["rows"])
        for r in poisoned:
            if r["date"] >= day:
                r["total"] = 99
        if water.fit(poisoned, "la_liga", day, "same_line_water") != water.fit(
                data["rows"], "la_liga", day, "same_line_water"):
            raise ValueError("joint_same_day_future_label_dependency")
        prior = [r for r in records if r["date"] < day]
        selected = choose(prior)
        receipts.append({"date": day, "target_ids": [r["id"] for r in targets],
                         "water_training_ids": model["training_ids"],
                         "prior_selection_ids": [r["id"] for r in prior],
                         "joint_selected": selected, "water_selected": fold["selected"]})
        for r in targets:
            m = idx["market"][r["id"]]
            if any(r[k] != m[k] for k in ("league", "date", "goals", "kickoff")):
                raise ValueError("joint_match_identity_conflict")
            p = idx["direction"][r["id"]]["arms"]["recommended"]
            mean = water.predict(r, model)
            refit_error = max(refit_error, abs(mean - water.predict(r, rebuilt)))
            if abs(mean - idx["totals"][r["id"]]["arms"]["same_line_water"]["mean"]) > 1e-10:
                raise ValueError("joint_stored_water_mean_conflict")
            prior_mean = mean if fold["selected"] == "same_line_water" else r["base_mean"]
            q = baselines[r["id"]]
            matrices = {"baseline": q}
            for name, target in (("implied_mean_joint", r["base_mean"]),
                                 ("fixed_water_joint", mean), ("prior_water_joint", prior_mean)):
                matrices[name] = project(q, p, target)
                independent = project(q, p, target, True)
                projection_error = max(projection_error, float(np.max(np.abs(matrices[name] - independent))))
            arms = {k: evaluate(qv, r, p) for k, qv in matrices.items()}
            arms["selected"] = copy.deepcopy(arms[selected])
            records.append({"id": r["id"], "league": r["league"], "date": day,
                            "goals": r["goals"], "line": r["line"], "direction": p,
                            "selected": selected, "arms": arms})
        print("phase1", day, "completed", len(records), "selected", selected, flush=True)
    if refit_error > 2e-6 or projection_error > 1e-10:
        raise ValueError("joint_independent_verification_conflict")
    if len(records) != len({r["id"] for r in records}):
        raise ValueError("joint_target_duplicate")
    summary = {a: metrics(records, a) for a in (*ARMS, "selected")}
    paired = {}
    for arm in ARMS[1:]:
        paired[arm] = {}
        for k in range(3):
            gains = [r["id"] for r in records if r["arms"][arm]["score_hits"][k] >
                     r["arms"]["baseline"]["score_hits"][k]]
            losses = [r["id"] for r in records if r["arms"][arm]["score_hits"][k] <
                      r["arms"]["baseline"]["score_hits"][k]]
            paired[arm][f"top{k+1}"] = {"gained": gains, "lost": losses, "net": len(gains)-len(losses)}
    audit = {"status": "PASS", "selected_baseline_reproduced": len(baselines),
             "selected_baseline_top3_reproduced": len(baselines),
             "maximum_baseline_nll_error": max_error, "joint_targets": len(records),
             "maximum_water_refit_error": refit_error, "maximum_projection_error": projection_error,
             "maximum_marginal_error": max(v["marginal_error"] for r in records for v in r["arms"].values()),
             "same_day_future_label_rejection": True, "production_activated": False}
    for path, value in hashes.items():
        if sha(path) != value:
            raise ValueError("joint_source_changed:" + path)
    dump(out / "predictions.json", records)
    dump(out / "folds.json", receipts)
    dump(out / "summary.json", {"metrics": summary, "paired": paired})
    dump(out / "verification.json", audit)
    lines = ["# 西甲比分与大小球联合分布验证", "",
             f"同分母{len(records)}场，固定当前胜平负OOF；原257场比分基线全部复现。",
             "市场隐含均值与水位均值作为联合矩阵的期望总进球约束；胜平负质量保持。",
             "大小球概率、亚洲拆注、收益全部从该矩阵计算。",
             "固定水位分支为已观察历史上的事后候选；prior分支沿用此前日期水位选择，"
             "selected使用此前日期三轴联合质量门。均不是新比赛或线上验收。", "",
             "| 方案 | Top1/2/3 | 比分NLL | 大小球命中/非走水 | 大小球NLL | 均注收益 |",
             "|---|---|---|---|---|---|"]
    for arm, m in summary.items():
        lines.append(f"| {arm} | {'/'.join(map(str,m['score_hits']))}/{m['rows']} | "
                     f"{m['score_nll']:.6f} | {m['totals_hits']}/{m['nonpush']} | "
                     f"{m['totals_nll']:.6f} | {m['net_return']:.6f} |")
    lines += ["", "固定边际意味着胜平负方向和概率完全不变。",
              "同日/未来标签污染、BFGS独立水位复拟合、二分独立投影及亚洲结算核验通过。",
              "数据截止与原始来源见[方法冻结](policy.json)；[逐场](predictions.json)、"
              "[净新增与丢失](summary.json)、[训练与选择ID](folds.json)、[核验](verification.json)。",
              "自动路由未切换。历史补抓不倒签赛前可用时点。", ""]
    (out / "report.md").write_text("\n".join(lines))
    print(json.dumps({"summary": summary, "audit": audit}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(ROOT.parent, args.output.resolve())
