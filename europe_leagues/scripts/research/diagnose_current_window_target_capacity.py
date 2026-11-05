"""第151轮固定冷启动的目标容量诊断；不训练、不筛样、不选规则。"""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_current_core import partition


def correct(row, p):
    return max(range(3), key=lambda c: p[c]) == row["label"]


def execute():
    output = WORK/"change_direction_round151_target_capacity_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    feature_path = WORK/"change_direction_round139_2026-11-01/features.json"
    prediction_path = WORK/"change_direction_round149_2026-11-01/predictions.json"
    preflight_path = WORK/"change_direction_round151_model_preflight_2026-11-01.json"
    core = ROOT/"scripts/research/research_market_current_core.py"
    paths = [Path(__file__).resolve(), feature_path, prediction_path, preflight_path, core]
    hashes = {str(p): digest(p) for p in paths}
    assert load(preflight_path)["status"] == "PASS_CURRENT_SEASON_MODEL_SYNTHETIC_ONLY"
    features, rows = load(feature_path), load(prediction_path)
    fi = {q["id"]: q for q in features}
    assert len(rows) == len({q["id"] for q in rows}) == 258 and len(fi) == len(features) == 1433
    cold_ids, learning_ids, folds = [], [], []
    for day, league in sorted({(q["date"], q["league"]) for q in rows}):
        targets = [q for q in rows if q["date"] == day and q["league"] == league]
        seasons = {fi[q["id"]]["season"] for q in targets}
        assert len(seasons) == 1
        past = [q for q in features if q["date"] < day and q["league"] == league]
        tuning, selection, calibration, bounds, days = partition(past, next(iter(seasons)))
        eligible = (len(days) >= 3 and len(tuning) >= 30 and
                    {q["label"] for q in tuning} == {0, 1, 2} and
                    len(selection) >= 5 and len(calibration) >= 5)
        ids = [q["id"] for q in targets]
        (learning_ids if eligible else cold_ids).extend(ids)
        folds.append({"date": day, "league": league, "target_ids": ids, "learned": eligible,
                      "boundaries": list(bounds), "selection_rows": len(selection),
                      "calibration_rows": len(calibration)})
    assert len(folds) == 88 and len(cold_ids) == 147 and len(learning_ids) == 111
    assert set(cold_ids).isdisjoint(learning_ids) and set(cold_ids+learning_ids) == {q["id"] for q in rows}
    cold = [q for q in rows if q["id"] in set(cold_ids)]
    active = [q for q in rows if q["id"] in set(learning_ids)]
    result = {}
    for suffix in ("pure", "market25", "round94_25"):
        def cold_probability(q):
            market = q["arms"]["market"]
            if suffix == "pure":
                return market
            base = q["arms"]["market" if suffix == "market25" else "round94_best"]
            return [.25*a+.75*b for a, b in zip(market, base)]
        fixed_hits = sum(correct(q, cold_probability(q)) for q in cold)
        required = 168-fixed_hits
        upper = fixed_hits+len(active)
        result[suffix] = {"fixed_cold_samples": len(cold), "fixed_cold_hits": fixed_hits,
                         "learnable_samples": len(active), "required_learnable_hits": required,
                         "required_learnable_accuracy_percent": 100*required/len(active),
                         "arithmetic_upper_hits": upper, "arithmetic_upper_accuracy_percent": 100*upper/258}
    market_cold = sum(correct(q, q["arms"]["market"]) for q in cold)
    market_active = sum(correct(q, q["arms"]["market"]) for q in active)
    round94_cold = sum(correct(q, q["arms"]["round94_best"]) for q in cold)
    round94_active = sum(correct(q, q["arms"]["round94_best"]) for q in active)
    assert market_cold+market_active == 139 and round94_cold+round94_active == 153
    groups = {}
    for league in sorted({q["league"] for q in rows}):
        cs = [q for q in cold if q["league"] == league]
        ac = [q for q in active if q["league"] == league]
        groups[league] = {"cold_samples": len(cs), "learning_samples": len(ac),
                         "cold_market_hits": sum(correct(q, q["arms"]["market"]) for q in cs),
                         "learning_market_hits": sum(correct(q, q["arms"]["market"]) for q in ac)}
    hashes_readback(hashes)
    lines = ["# 第151轮固定冷启动对65%目标的限制", "",
        "本表为赛后算术容量诊断，不是第151轮训练或预测结果。分母保持完整258，"
        "超过65%需要至少168场命中；按已注册资格得到147场固定冷启动、111场可学习目标。"
        "标签仅用于本报告的描述性计数，不进入当前预测参数选择。", "",
        "| 固定输出分支 | 冷启动命中/147 | 可学习目标 | 达标所需可学习命中 | 所需比例% | 全命中算术上界/258 |",
        "|---|---:|---:|---:|---:|---:|"]
    for name, q in result.items():
        lines.append(f"| {name} | {q['fixed_cold_hits']} | {q['learnable_samples']} | "
                     f"{q['required_learnable_hits']} | {q['required_learnable_accuracy_percent']:.4f} | "
                     f"{q['arithmetic_upper_hits']} |")
    lines += ["", f"真实盘口在冷启动147场命中{market_cold}，可学习111场命中{market_active}，"
              "合计139/258；历史固定基线round94_best在对应两组命中"
              f"{round94_cold}、{round94_active}，合计153/258。",
              "四个第151轮纯模型采用相同资格，因此冷启动身份相同。"
              "pure与market25的冷启动方向保持盘口；round94_25按固定25%盘口加75%历史基线组合，"
              "其方向不能简单计为完整round94_best。", "",
              "| 联赛 | 冷启动目标 | 可学习目标 | 冷启动盘口命中 | 可学习盘口命中 |",
              "|---|---:|---:|---:|---:|"]
    for league, q in groups.items():
        lines.append(f"| {league} | {q['cold_samples']} | {q['learning_samples']} | "
                     f"{q['cold_market_hits']} | {q['learning_market_hits']} |")
    lines += ["", "算术上界假设全部111场可学习目标都命中，并非可实现性能或泛化保证。"
              "不得用删冷启动目标、下调资格、事后选联赛赢家或倒用赛果制造达标。"
              "第150、151轮参数及资格保持冻结；后续方案若改变历史利用方式，须先独立登记和核验。"
              "小本季样本、高比例固定盘口与反复使用同一队列的选择偏差仍是风险。", ""]
    text = "\n".join(lines)
    report.write_text(text)
    assert report.read_text() == text
    hashes[str(report)] = digest(report)
    hashes_readback(hashes)
    save(output, {"status": "PASS_DESCRIPTIVE_ARITHMETIC_CAPACITY_ONLY", "full_target_denominator": 258,
                  "goal_required_hits": 168, "model_training_results_claimed": False,
                  "cold_target_ids": cold_ids, "learning_target_ids": learning_ids, "folds": folds,
                  "branches": result, "by_league": groups, "source_hashes": hashes,
                  "fitted_or_selected_rules": False, "production_activation": False})
    print("CAPACITY151_DIAGNOSTIC_PASS", result, flush=True)


if __name__ == "__main__":
    execute()
