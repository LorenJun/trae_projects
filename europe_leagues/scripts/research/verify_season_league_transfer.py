"""独立核验前季冻结模型，并补查避免双重冷启动的三盘残差。"""
import argparse
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research import research_season_league_features as source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    assert out.is_dir()
    supplement = out/"previous_season_frozen_market"
    assert not supplement.exists()
    supplement.mkdir()
    rows = source.read(out/"input_rows.json")
    summaries = source.read(out/"summary.json")
    transfers = source.read(out/"transfer_predictions.json")
    source.dump(supplement/"registration.json", {
        "schema": "previous_season_frozen_market_supplement_v1",
        "source_registration_hash": source.digest(out/"registration.json"),
        "script_hash": source.digest(__file__),
        "native_prediction": "same_league_previous_season_frozen_only_no_current_season_training",
        "market_fit": "same_league_current_season_admitted_strictly_before_target_Beijing_day",
        "reason": "diagnostic_supplement_after_observing_double_coldstart",
        "observed_research_only": True, "production_activation": False})
    lookup = {r["id"]: r for r in transfers}
    models, count, error = [], 0, 0.
    for league, season in sorted({(r["league"], r["season"]) for r in rows if r["season"] != "2024"}):
        training = [r for r in rows if r["league"] == league and
                    r["season"] == str(int(season)-1) and r["features"]]
        targets = [r for r in rows if r["league"] == league and r["season"] == season and r["features"]]
        assert max(r["date"] for r in training) < min(r["date"] for r in targets)
        fitted = {}
        for name, names in source.GROUPS.items():
            model = source.fit(training, names)
            alternate = source.fit(training, names, alternate=True)
            fitted[name] = model
            for r in targets:
                p, q = source.predict(r, model), source.predict(r, alternate)
                assert p == lookup[r["id"]]["arms"][name]
                assert np.argmax(p) == np.argmax(q)
                error = max(error, max(abs(a-b) for a, b in zip(p, q)))
                count += 1
        models.append({"league": league, "target_season": season,
                       "trained_season": str(int(season)-1), "models": fitted})
    assert error < 1e-6
    source.dump(supplement/"frozen_native_models.json", models)
    ps, folds, result = source.market(rows, transfers, summaries, supplement)
    qs, _, altresult = source.market(rows, transfers, summaries, supplement, alternate=True)
    market_error = 0.
    for p, q in zip(ps, qs):
        for name in p["arms"]:
            market_error = max(market_error, max(abs(a-b) for a, b in zip(p["arms"][name], q["arms"][name])))
            assert np.argmax(p["arms"][name]) == np.argmax(q["arms"][name])
    assert market_error < 1e-6 and result["routes"] == altresult["routes"]
    changes = []
    for r in ps:
        for name, p in r["arms"].items():
            if name != "base" and np.argmax(p) != np.argmax(r["arms"]["base"]):
                changes.append({k: r[k] for k in ("id", "league", "event", "goals", "label")} |
                               {"candidate": name, "old": r["arms"]["base"], "new": p})
    source.dump(supplement/"changes.json", changes)
    diagnostics = {}
    for league in result["per_league"]:
        lf = [f for f in folds if f["league"] == league and f["candidate"] == "baseline12"]
        diagnostics[league] = {
            "market_targets": sum(r["league"] == league for r in ps),
            "native_feature_available": sum(r["league"] == league and r["season"] == "2026"
                                            for r in transfers),
            "trained_market_dates": sum(f["models"]["draw"]["trained"] for f in lf),
            "maximum_market_training_rows": max(len(f["models"]["draw"]["training_ids"]) for f in lf)}
    audit = {"status": "PASS", "previous_season_models_refitted": len(models)*len(source.GROUPS),
             "native_predictions_checked": count, "maximum_native_error": error,
             "market_heads_refitted": len(folds)*2, "maximum_market_error": market_error,
             "previous_season_dates_strictly_prior": True,
             "execution": diagnostics, "production_activation": False}
    source.dump(supplement/"verification.json", audit)
    lines = ["# 前季冻结模型：三盘冷启动补查", "",
             "本项在观察到双重冷启动后追加，属于研究诊断。基本面模型只训练上一季，"
             "整个目标赛季冻结；残差头只训练本联赛当前赛季目标北京日前合格三盘样本。", "",
             "|联赛|旧季稳定候选内保留|命中前→后|NLL前→后|平局TP/FP前→后|",
             "|---|---|---|---|---|"]
    for league, sm in result["per_league"].items():
        b, n = sm["metrics"]["base"], sm["metrics"][sm["retained"]]
        lines.append(f"|{league}|{sm['retained']}|{b['hits']}/{b['n']}→{n['hits']}/{n['n']}|"
                     f"{b['nll']:.6f}→{n['nll']:.6f}|"
                     f"{b['draw_tp']}/{b['draw_fp']}→{n['draw_tp']}/{n['draw_fp']}|")
    b, n = result["combined"]["base"], result["combined"]["retained"]
    lines += ["", f"组合{b['hits']}/257→{n['hits']}/257，NLL {b['nll']:.6f}→{n['nll']:.6f}，"
              f"Brier {b['brier']:.6f}→{n['brier']:.6f}。不自动切换生产。",
              "", "[全部消融](market_summary.json) · [逐场改判](changes.json) · "
              "[独立核验](verification.json) · [前季冻结模型](frozen_native_models.json)", ""]
    (supplement/"report.md").write_text("\n".join(lines))
    source.dump(supplement/"manifest.json", {"files": {p.name: source.digest(p)
        for p in sorted(supplement.iterdir()) if p.is_file() and p.name != "manifest.json"}})
    print(result, flush=True)
    print(audit, flush=True)


if __name__ == "__main__":
    main()
