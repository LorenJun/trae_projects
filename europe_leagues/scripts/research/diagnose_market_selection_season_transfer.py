"""历史选轮的赛季迁移诊断；不拟合、不选择规则、不改变评估队列。"""
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback


def losses(rows, probabilities):
    assert len(rows) == len(probabilities)
    result = {}
    for season in ("2025", "2026"):
        pairs = [(r, p) for r, p in zip(rows, probabilities) if r["season"] == season]
        result[season] = {"rows": len(pairs)}
        if pairs:
            n = len(pairs)
            model = math.fsum(-math.log(p[r["label"]]) for r, p in pairs)/n
            market = math.fsum(-math.log(r["arms"]["market"][r["label"]]) for r, _ in pairs)/n
            result[season].update(model_nll=model, market_nll=market, delta=model-market)
    return result


def execute():
    output = WORK/"change_direction_selection_season_transfer_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    receipt = load(WORK/"change_direction_round148_report_readback_2026-11-01.json")
    assert receipt["status"] == "PASS_REPORT_AND_FINAL_SOURCE_READBACK"
    paths = [Path(__file__).resolve(), WORK/"change_direction_round148_report_readback_2026-11-01.json"]
    paths += [WORK/f"change_direction_round{n}_2026-11-01/{k}.json"
              for n in (148, 149) for k in ("predictions", "folds", "features", "summary")]
    hashes = {str(p): digest(p) for p in paths}
    result = {}
    partition_checks = loss_checks = 0
    for n, prefix, segment, checkpoint in (
        (148, "market_hierarchy148_", "validation", "validation_checkpoints"),
        (149, "market_decision149_", "selection", "selection_checkpoints")):
        folder = WORK/f"change_direction_round{n}_2026-11-01"
        rows, folds = load(folder/"predictions.json"), load(folder/"folds.json")
        features = load(folder/"features.json")
        fi, ri = {q["id"]: q for q in features}, {q["id"]: q for q in rows}
        assert len(fi) == len(features) == 1433 and len(ri) == len(rows) == 258 and len(folds) == 88
        names = [k for k in rows[0]["arms"] if k.startswith(prefix) and
                 not k.endswith(("_market25", "_round94_25"))]
        assert len(names) == 4
        round_result = {}
        for name in names:
            records, covered = [], []
            for fold in folds:
                meta = fold["schemes"][name]
                target_ids = fold["target_ids"]
                covered.extend(target_ids)
                past = [q for q in features if q["date"] < fold["date"] and q["league"] == fold["league"]]
                assert [q["id"] for q in past] == fold["training_ids"] == meta["training_ids"]
                selected_rows = [fi[k] for k in meta[segment+"_ids"]]
                assert all(q["date"] < fold["date"] and q["league"] == fold["league"] for q in selected_rows)
                current = sum(q["season"] == "2026" for q in selected_rows)
                assert meta[segment+"_current_rows"] == current
                old = len(selected_rows)-current
                assert all(q["season"] in ("2025", "2026") for q in selected_rows)
                calibration_current = meta.get("calibration_current_rows")
                calibration_rows = len(meta["calibration_ids"]) if "calibration_ids" in meta else None
                data = {"date": fold["date"], "league": fold["league"], "target_ids": target_ids,
                        "selection_rows": len(selected_rows), "selection_old_rows": old,
                        "selection_current_rows": current,
                        "selection_current_weight_fraction": current/(current+.25*old),
                        "calibration_rows": calibration_rows,
                        "calibration_current_rows": calibration_current,
                        "learned": meta["learned"], "steps": meta["selected_steps"],
                        "lambda": meta["selected_lambda"], "offset": meta.get("selected_offset", 0.)}
                if meta["learned"]:
                    selected = min(meta[checkpoint], key=lambda q: (
                        q["shrink"]["weighted_nll"], q["steps"], q["shrink"]["lambda"]))
                    assert (data["steps"], data["lambda"]) == (
                        selected["steps"], selected["shrink"]["lambda"])
                    p = [[(1-data["lambda"])*a+data["lambda"]*b for a, b in
                          zip(q["arms"]["market"], predicted)]
                         for q, predicted in zip(selected_rows, selected["probabilities"])]
                    assert len(p) == len(selected_rows)
                    seasonal = losses(selected_rows, p)
                    denominator = .25*old+current
                    scalar_nll = math.fsum((.25 if q["season"] == "2025" else 1.)*
                        -math.log(prob[q["label"]]) for q, prob in zip(selected_rows, p))/denominator
                    assert abs(scalar_nll-selected["shrink"]["weighted_nll"]) < 1e-10
                    data["selection_season_losses"] = seasonal
                    loss_checks += 1
                target_rows = [ri[k] for k in target_ids]
                assert all(q["date"] == fold["date"] and q["league"] == fold["league"] for q in target_rows)
                data["target_postmatch_nll_delta"] = math.fsum(
                    -math.log(q["arms"][name][q["label"]])+
                    math.log(q["arms"]["market"][q["label"]]) for q in target_rows)/len(target_rows)
                records.append(data)
                partition_checks += 1
            assert len(covered) == len(set(covered)) == 258 and set(covered) == set(ri)
            counts = [r["selection_current_rows"] for r in records]
            summary = {"folds": len(records), "zero_current_selection_folds": counts.count(0),
                "current_selection_counts_min_median_max": [min(counts), statistics.median(counts), max(counts)],
                "fold_counts_by_current_rows": {
                    "zero": sum(v == 0 for v in counts),
                    "one_to_four": sum(1 <= v <= 4 for v in counts),
                    "five_to_nine": sum(5 <= v <= 9 for v in counts),
                    "ten_or_more": sum(v >= 10 for v in counts)},
                "mean_current_selection_weight_fraction": statistics.mean(
                    r["selection_current_weight_fraction"] for r in records)}
            if n == 149:
                cc = [r["calibration_current_rows"] for r in records]
                summary["zero_current_calibration_folds"] = cc.count(0)
                summary["calibration_current_counts_min_median_max"] = [min(cc), statistics.median(cc), max(cc)]
            round_result[name] = {"summary": summary, "folds": records}
        result[str(n)] = round_result
    hashes_readback(hashes)
    lines = ["# 历史选轮的赛季迁移诊断", "",
        "完整258目标、88个联赛/北京日窗口，固定纳入第148、149轮各四个纯模型。"
        "第148轮最终核验已通过；第149轮仅使用训练输出作描述，未冒称完整独立核验通过。"
        "所有参数已预注册；本诊断不拟合或选择阈值，不修改第149、150轮策略。",
        "本赛季是2026–27（season=2026），旧赛季是2025–26（season=2025）。"
        "下表分母为88个窗口；不同窗口历史重叠，不把历史行累计数冒称独立样本数。", "",
        "| 轮次 | 固定模型 | 无本季选轮样本的窗口/88 | 本季选轮行数最小/中位/最大 | 本季平均有效权重% | 无本季校准样本窗口/88 |",
        "|---|---|---:|---|---:|---:|"]
    for n, models in result.items():
        for name, data in models.items():
            q = data["summary"]
            counts = "/".join(str(v) for v in q["current_selection_counts_min_median_max"])
            cc = q.get("zero_current_calibration_folds", "不适用")
            lines.append(f"| {n} | {name} | {q['zero_current_selection_folds']} | {counts} | "
                         f"{q['mean_current_selection_weight_fraction']*100:.4f} | {cc} |")
    lines += ["", "逐折历史选轮NLL已按旧/新赛季分别复算；加权总NLL与既有选择收据一致。"
              "窗口中缺本季标签意味着该窗口的选轮或校准不能从本季监督学习；"
              "这不等同于时间泄漏，也不证明增加本季权重必然有效。"
              "目标赛后NLL差只作迁移描述，不能用于倒选当前模型。", "",
              f"独立分段检查{partition_checks}组、选轮加权NLL复算{loss_checks}组。"
              "完整逐折身份、历史新旧季损失及目标描述差值见JSON；反复研究的选择偏差未校正，"
              "无未触碰留出集，不自动激活生产。", ""]
    text = "\n".join(lines)
    report.write_text(text)
    assert report.read_text() == text
    hashes[str(report)] = digest(report)
    hashes_readback(hashes)
    save(output, {"status": "PASS_DESCRIPTIVE_SEASON_TRANSFER_ONLY",
                  "full_target_denominator": 258, "unique_league_day_folds_per_round": 88,
                  "round149_final_audit_claimed": False, "partition_checks": partition_checks,
                  "weighted_selection_nll_checks": loss_checks, "results": result,
                  "source_hashes": hashes, "fitted_or_selected_rules": False,
                  "production_activation": False, "untouched_holdout": False})
    print("SEASON_TRANSFER_DIAGNOSTIC_PASS", partition_checks, loss_checks, flush=True)
    for n, models in result.items():
        print(n, next(iter(models.values()))["summary"], flush=True)


if __name__ == "__main__":
    execute()
