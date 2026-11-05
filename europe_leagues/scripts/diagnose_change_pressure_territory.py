"""完整历史压迫创新复算及无赛果特征增量诊断；不报告模型命中率。"""
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_pressure_territory_history import PressureTerritoryHistory, POLICY
from scripts.research_change_three_seasons import load, save, design


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def execute(workspace):
    out = workspace/"change_direction_pressure_territory_diagnostic_2026-11-01"
    assert out.parent.is_dir() and not out.exists()
    source = workspace/"change_direction_recovered_history_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    paths = {str(Path(__file__).resolve()),
             str(ROOT/"scripts/research_change_pressure_territory_history.py"),
             str(ROOT/"scripts/research_change_three_seasons.py"),
             str(ROOT/"scripts/research_change_compact.py"),
             str(ROOT/"scripts/research_change_causal_opponent_changepoint.py"),
             str(source/"features.json"), str(source/"raw.json"),
             str(incumbent/"folds.json"), str(incumbent/"predictions.json")}
    for parent in (source, incumbent):
        paths.add(str(parent/"source_hashes.json"))
        for p, sha in load(parent/"source_hashes.json").items():
            assert digest(Path(p)) == sha, p
            paths.add(p)
    hashes = {p: digest(Path(p)) for p in paths}
    raw, native = load(source/"raw.json"), load(source/"features.json")
    before = load(incumbent/"predictions.json")
    assert (len(raw), len(native), len(before)) == (3908, 3686, 258)
    assert len({r["id"] for r in raw}) == len(raw)
    ri = {r["id"]: r for r in raw}
    history = PressureTerritoryHistory(raw, True)
    features = history.build(native)
    fi = {r["id"]: r for r in features}
    leaves = 0
    for original, q in zip(native, features):
        assert all(q[k] == v for k, v in original.items())
        for tail, deps in zip(q["cp_dependency_ids"], q["pressure_nested_dependency_ids"]):
            assert set(tail) <= set(deps)
            for ident in deps:
                r = ri[ident]
                assert r["league"] == q["league"] and r["date"] < q["date"]
                leaves += 1
    out.mkdir()
    save(out/"policy.json", {**POLICY, "projection": {
        "kind": "weighted_training_only_ridge_reconstruction", "ridge": 1.,
        "no_outcomes_used": True, "selection": "none",
        "does_not_prove_predictive_information": True}})
    save(out/"source_hashes.json", hashes)
    save(out/"features.json", features)
    print("FEATURES_PASS", len(features), history.checks, "nested_leaves", leaves, flush=True)
    folds, pollution = [], 0
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            targets = [fi[r["id"]] for r in before if r["date"] == day and r["league"] == league]
            training = [r for r in features if r["date"] < day and r["league"] == league]
            X = np.array([design(r) for r in training])
            Y = np.array([r["cp_features"] for r in training])
            assert X.shape[1] == 98 and Y.shape[1] == 24
            w = np.array([1. if r["season"] == "2026" else .25 for r in training])
            mu = np.average(X, axis=0, weights=w)
            scale = np.sqrt(np.average((X-mu)**2, axis=0, weights=w))
            scale[scale < 1e-12] = 1.
            ym = np.average(Y, axis=0, weights=w)
            A = (X-mu)/scale
            gram = A.T@(w[:, None]*A)+np.eye(98)
            rhs = A.T@(w[:, None]*(Y-ym))
            beta = np.linalg.solve(gram, rhs)
            normal_error = float(np.max(abs(gram@beta-rhs)))
            assert normal_error < 1e-8
            residual = Y-ym-A@beta
            variance = np.average((Y-ym)**2, axis=0, weights=w)
            remaining = np.average(residual**2, axis=0, weights=w)
            fraction = remaining/np.maximum(variance, 1e-12)
            assert np.isfinite(fraction).all()
            # No target outcome is read by either the projection or the history.
            changed_raw = copy.deepcopy(history.leagues[league])
            for r in changed_raw:
                if r["date"] >= day:
                    r.update(label=2, goals=[99, 88], xg=[77., 66.],
                             process_statistics=[[999.]*8]*2)
            mutated = PressureTerritoryHistory(changed_raw)
            changed = mutated.build(targets)
            for a, b in zip(targets, changed):
                for field in ("cp_features", "cp_dependency_ids", "pressure_nested_dependency_ids"):
                    assert a[field] == b[field]
            pollution += 1
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in training],
                          "target_ids": [r["id"] for r in targets],
                          "training_max_date": max(r["date"] for r in training),
                          "reconstruction_remaining_variance_fraction": fraction.tolist(),
                          "ridge_normal_equation_max_error": normal_error})
        print(day, "folds", len(folds), "future_pollution_pass", pollution, flush=True)
    assert len(folds) == pollution == 88
    ids = [ident for f in folds for ident in f["target_ids"]]
    assert len(ids) == len(set(ids)) == 258 and set(ids) == {r["id"] for r in before}
    # All 365 current native rows; these are process forecasts, not football
    # outcome predictions. The 107 rows outside the market queue remain here.
    forecast_errors = {n: [] for n in ("opponent_only", "own_level", "own_level_plus_change")}
    by_league = {}
    current = [q for q in features if q["season"] == "2026"]
    assert len(current) == 365
    for q in current:
        team_vectors = [history.team(q, q[k])[0] for k in ("home_id", "away_id")]
        local = {n: [] for n in forecast_errors}
        for side in (0, 1):
            expected, _ = history.expected(q, side)
            actual = history.values(q, side)
            own = team_vectors[side]
            forecasts = {"opponent_only": expected,
                         "own_level": expected+own[:4]*POLICY["orientation"],
                         "own_level_plus_change": expected+(own[:4]+own[4:8])*POLICY["orientation"]}
            for name, pred in forecasts.items():
                error = (actual-pred)**2
                forecast_errors[name].append(error.tolist())
                local[name].append(error.tolist())
        league = by_league.setdefault(q["league"], {n: [] for n in forecast_errors})
        for name in local:
            league[name].extend(local[name])
    save(out/"folds.json", folds)
    save(out/"process_squared_errors.json", forecast_errors)
    summary = {
        "status": "PASS_DIAGNOSTIC_ONLY", "not_model_accuracy_validation": True,
        "raw_rows": len(raw), "native_rows": len(features), "current_process_rows": len(current),
        "current_process_sides": 730, "target_rows": 258, "folds": 88,
        "future_pollution_folds": pollution, "nested_dependency_leaves": leaves,
        "checks": history.checks,
        "training_reconstruction_by_league": {
            league: np.median([f["reconstruction_remaining_variance_fraction"]
                               for f in folds if f["league"] == league], axis=0).tolist()
            for league in sorted({f["league"] for f in folds})},
        "process_mse_overall": {n: np.mean(v, axis=0).tolist() for n, v in forecast_errors.items()},
        "process_mse_by_league": {league: {
            n: np.mean(v, axis=0).tolist() for n, v in errors.items()}
            for league, errors in sorted(by_league.items())},
        "limitations": ["reconstruction novelty is not predictive information",
                       "process MSE is descriptive on previously inspected history",
                       "no football outcome selection or accuracy claimed",
                       "365 process rows do not replace the 258 three-market denominator"],
    }
    # Read every written feature back; independently reconstruct cp from team
    # blocks, then verify source stability before issuing a receipt.
    reread = load(out/"features.json")
    assert reread == features
    for q in reread:
        h = history.team(q, q["home_id"])[0].tolist()
        a = history.team(q, q["away_id"])[0].tolist()
        independent = [h[j]-a[j] for j in range(12)]+[(h[j]+a[j])/2 for j in range(12)]
        np.testing.assert_array_equal(q["cp_features"], independent)
    for p, sha in hashes.items():
        assert digest(Path(p)) == sha, p
    report = ["# 压迫与推进创新：完整历史诊断", "",
              "此结果只核验特征与过程预测，不是第121轮模型成绩；未根据258场赛果选特征。",
              "", f"原始3908、native3686、三盘目标258、88折未来污染均通过；嵌套依赖{leaves}项。",
              "压迫列原本已为log1p(PPDA)，未二次取对数；推进计数仅取一次log1p。",
              "基础98维已有压迫水平/变化/场地差；第104轮已有推进变点。本诊断测试逐历史时点冻结对手后的创新。",
              "", "过程MSE按压迫自身、压迫对手、推进自身、推进对手顺序，完整365场730方："]
    for n, values in summary["process_mse_overall"].items():
        report.append(f"- {n}: "+", ".join(f"{v:.6f}" for v in values))
    report += ["", "同联赛、严格早于目标日的98维加权ridge重构剩余方差比例（88折分联赛中位数）："]
    for league, values in summary["training_reconstruction_by_league"].items():
        report.append(f"- {league}: "+", ".join(f"{v:.3f}" for v in values))
    report += ["", "剩余方差不能证明胜平负预测增益；过程MSE也不能替代三盘队列Top1、概率质量与整日风险核验。",
               "当前历史最佳仍153/258（59.3023%），超过65%至少需168场。未激活生产。", ""]
    report_path = out/"report.md"
    report_path.write_text("\n".join(report))
    summary["source_hashes"] = hashes
    summary["artifact_hashes"] = {str(out/(n+".json")): digest(out/(n+".json")) for n in (
        "policy", "source_hashes", "features", "folds", "process_squared_errors")}
    summary["report_sha256"] = digest(report_path)
    save(out/"receipt.json", summary)
    assert load(out/"receipt.json") == summary
    for p, sha in summary["artifact_hashes"].items():
        assert digest(Path(p)) == sha
    assert digest(report_path) == summary["report_sha256"]
    print("PASS_DIAGNOSTIC_ONLY", summary["process_mse_overall"], flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
