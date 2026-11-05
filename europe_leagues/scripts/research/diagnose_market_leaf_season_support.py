"""已核验几何树的逐叶跨季监督诊断；只复算，不拟合或选新方向。"""
import argparse
from collections import Counter
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_market_geometry_tree import independent_vectors
from scripts.research.research_market_hierarchy_tree import initial, scalar_sigmoid
from scripts.research.research_market_tree_core import traverse
from scripts.research.research_state_exposure import WORK, hashes_readback


def sign(x):
    return (x > 1e-12)-(x < -1e-12)


def diagnose(past, targets, spec, fit):
    assert [r["id"] for r in past] == fit["training_ids"]
    assert all(r["date"] < targets[0]["date"] for r in past)
    assert all(r["league"] == targets[0]["league"] for r in past)
    assert all(r["season"] in ("2025", "2026") for r in past)
    vectors = [independent_vectors(r, spec["design"]) for r in past+targets]
    xs = [[[float(np.float32(v)) for v in pair[h]] for pair in vectors] for h in (0, 1)]
    z = initial(past).tolist()
    records, checks = [], 0
    for step, saved in enumerate(fit["steps"]):
        updates = [[0., 0.] for _ in past]
        for h, tree in enumerate(saved["heads"]):
            assigned = [traverse(x, tree) for x in xs[h][:len(past)]]
            target_assigned = [traverse(x, tree) for x in xs[h][len(past):]]
            for leaf in tree["leaves"]:
                all_ids = [i for i, key in enumerate(assigned) if key == leaf["id"]]
                effective = [i for i in all_ids if h == 0 or past[i]["label"] != 1]
                seasons = {}
                for season, w in (("2025", .25), ("2026", 1.)):
                    ids = [i for i in effective if past[i]["season"] == season]
                    gradient = math.fsum(w*((past[i]["label"] == (1 if h == 0 else 0))-
                                           scalar_sigmoid(z[i][h])) for i in ids)
                    curvature = math.fsum(w*scalar_sigmoid(z[i][h])*
                                          (1-scalar_sigmoid(z[i][h])) for i in ids)
                    seasons[season] = {
                        "rows": len(ids), "weight": w*len(ids),
                        "gradient": gradient, "curvature": curvature}
                old, current = seasons["2025"], seasons["2026"]
                gradient = old["gradient"]+current["gradient"]
                curvature = old["curvature"]+current["curvature"]
                update = max(-2., min(2., gradient/(curvature+.3)))
                assert leaf["n_all"] == len(all_ids) and leaf["n_effective"] == len(effective)
                assert abs(gradient-leaf["gradient"]) < 1e-10
                assert abs(curvature-leaf["hessian"]) < 1e-10
                assert abs(update-leaf["update"]) < 1e-10
                assert abs(old["weight"]+current["weight"]-leaf["weight"]) < 1e-10
                for i in all_ids:
                    updates[i][h] = update
                ids = [r["id"] for r, key in zip(targets, target_assigned) if key == leaf["id"]]
                records.append({
                    "step": step+1, "head": h, "leaf": leaf["id"], "seasons": seasons,
                    "target_ids": ids,
                    "no_current_supervision": current["rows"] == 0,
                    "old_weight_dominates": old["weight"] > current["weight"],
                    "opposed_season_gradients": sign(old["gradient"])*sign(current["gradient"]) == -1,
                    "combined_opposes_current": sign(gradient)*sign(current["gradient"]) == -1,
                    "current_rows_below25": current["rows"] < 25,
                    "full_update": update})
                checks += 1
        z = [[a+.05*b for a, b in zip(row, update)] for row, update in zip(z, updates)]
    return records, checks


def aggregate(records):
    weights = [len(r["target_ids"]) for r in records]
    total = sum(weights)
    flags = ("no_current_supervision", "old_weight_dominates", "opposed_season_gradients",
             "combined_opposes_current", "current_rows_below25")
    return {
        "leaf_steps": len(records), "target_step_exposures": total,
        "unique_target_rows": len({key for r in records for key in r["target_ids"]}),
        "leaf_step_flags": {f: sum(r[f] for r in records) for f in flags},
        "target_step_flags": {f: sum(w*r[f] for r, w in zip(records, weights)) for f in flags},
        "weighted_current_rows_per_target_step": (
            math.fsum(w*r["seasons"]["2026"]["rows"] for r, w in zip(records, weights))/total
            if total else None)}


def execute(round_number):
    stem = f"change_direction_round{round_number}_leaf_season_support_2026-11-01"
    output, report = WORK/(stem+".json"), WORK/(stem+".md")
    assert not output.exists() and not report.exists()
    parent_path = WORK/f"change_direction_round{round_number}_report_readback_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_REPORT_AND_FINAL_SOURCE_READBACK"
    assert parent["full_target_denominator"] == 258
    folder = WORK/f"change_direction_round{round_number}_2026-11-01"
    paths = [folder/(n+".json") for n in ("features", "predictions", "folds")]
    hashes = dict(parent["source_hashes"])
    for path in (parent_path, Path(__file__).resolve(), *paths):
        h = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == h
        hashes[str(path)] = h
    hashes_readback(hashes)
    features, rows, folds = map(load, paths)
    fi, ri = {r["id"]: r for r in features}, {r["id"]: r for r in rows}
    assert len(features) == len(fi) == 1433 and len(rows) == len(ri) == 258 and len(folds) == 88
    data, coverage = {}, []
    checks = target_controls = 0
    for fold in folds:
        coverage.extend(fold["target_ids"])
        past = [fi[k] for k in fold["training_ids"]]
        targets = [fi[k] for k in fold["target_ids"]]
        for name, meta in fold["schemes"].items():
            data.setdefault(name, [])
            if not meta["learned"]:
                continue
            tokens = name.rsplit("_", 2)
            spec = {"design": tokens[-2], "depth": int(tokens[-1].removeprefix("depth"))}
            records, n = diagnose(past, targets, spec, meta["full_fit"])
            checks += n
            # This diagnosis must not read any target result fields.
            poisoned = [{**r, "label": -999, "goals": [999, 888], "xg": [777, 666],
                         "process_statistics": [[999.]*8]*2,
                         "shot_statistics": [[999.]*13]*2} for r in targets]
            altered, nn = diagnose(past, poisoned, spec, meta["full_fit"])
            assert records == altered and n == nn
            target_controls += 1
            data[name].extend({**r, "date": fold["date"], "league": fold["league"]}
                              for r in records)
        print("LEAF_SEASON_DIAG", round_number, fold["date"], fold["league"], checks, flush=True)
    assert Counter(coverage) == Counter(ri.keys()) and len(data) == 4
    grouped = {name: {
        "overall": {str(h): aggregate([r for r in records if r["head"] == h]) for h in (0, 1)},
        "by_league": {league: {
            str(h): aggregate([r for r in records if r["head"] == h and r["league"] == league])
            for h in (0, 1)} for league in sorted({r["league"] for r in rows})}}
        for name, records in data.items()}
    lines = [
        f"# 第{round_number}轮：树叶的跨季监督与梯度贡献", "",
        "覆盖完整258场、88个联赛/北京日窗口及四个已核验固定规格。仅复算已选完整树；"
        "未新增拟合、选轮、预测概率或模型方向，目标赛果字段污染不改变诊断。",
        "表中分母是目标×树轮次暴露，同一目标可重复；不冒称独立258场准确率。"
        "没有树更新的窗口仍在覆盖队列中，但不会产生目标×轮次暴露。"
        "条件主客头只监督非平局。季权重沿用旧季0.25、本季1，逐叶复算G、H及Newton叶更新。",
        "梯度异向仅表明在当前拟合状态下两季标签残差的方向不同，不能证明旧季无效或因果漂移。"
        "本季不足25行不等于违反总有效叶25行的训练约束。",
        "不根据目标结果筛样或选择联赛赢家；重复研究选择偏差仍未校正，不激活生产。", "",
        "| 模型 | 分支 | 目标×轮次 | 无本季监督 | 旧季权重占优 | 两季梯度异向 | 合并梯度逆本季 | 本季不足25 | 平均本季行数 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, scopes in grouped.items():
        for h, q in scopes["overall"].items():
            flags = q["target_step_flags"]
            mean = q["weighted_current_rows_per_target_step"]
            values = [str(flags[f]) for f in ("no_current_supervision", "old_weight_dominates",
                      "opposed_season_gradients", "combined_opposes_current", "current_rows_below25")]
            lines.append("| "+" | ".join([name, "平局" if h == "0" else "条件主客",
                str(q["target_step_exposures"]), *values, "-" if mean is None else f"{mean:.6f}"])+" |")
    lines += ["", f"独立季贡献叶复算{checks}组，目标结果污染控制{target_controls}组。", ""]
    text = "\n".join(lines)
    hashes_readback(hashes)
    report.write_text(text)
    assert report.read_text() == text
    hashes[str(report)] = digest(report)
    save(output, {
        "status": "PASS_AUDITED_LEAF_SEASON_SUPPORT_DIAGNOSTIC_ONLY",
        "round": round_number, "full_target_denominator": 258, "folds": 88,
        "leaf_contribution_checks": checks, "target_result_pollution_controls": target_controls,
        "grouped": grouped, "leaf_records": data, "source_hashes": hashes,
        "no_model_fit": True, "new_forecasts": False, "production_activation": False,
        "scope": "selected_full_fit_leaf_steps_not_unselected_oof_trees"})
    hashes_readback(hashes)
    print("LEAF_SEASON_SUPPORT_PASS", round_number, checks, target_controls, len(hashes), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round", type=int, choices=(154, 155, 156, 157), required=True)
    execute(parser.parse_args().round)
