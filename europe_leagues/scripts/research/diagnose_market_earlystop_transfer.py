"""第145轮选轮收益迁移诊断；描述性研究，不选择模型或更改预测。"""
from collections import Counter
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback


def auc(rows, name, outcome):
    positive = [r["arms"][name][outcome] for r in rows if r["label"] == outcome]
    negative = [r["arms"][name][outcome] for r in rows if r["label"] != outcome]
    assert positive and negative
    pairwise = math.fsum(1. if a > b else .5 if a == b else 0.
                        for a in positive for b in negative)/(len(positive)*len(negative))
    # Independently sum ROC trapezoids, treating each tied score as one threshold.
    scores = sorted({r["arms"][name][outcome] for r in rows}, reverse=True)
    by_score = {s: Counter() for s in scores}
    for row in rows:
        by_score[row["arms"][name][outcome]][row["label"] == outcome] += 1
    tp = fp = area = 0.
    for score in scores:
        old_tp, old_fp = tp, fp
        tp += by_score[score][True]/len(positive)
        fp += by_score[score][False]/len(negative)
        area += (fp-old_fp)*(tp+old_tp)/2
    assert abs(area-pairwise) < 1e-12
    return pairwise, len(positive)*len(negative)


def execute():
    final_path = WORK/"change_direction_round145_final_audit_2026-11-01.json"
    readback_path = WORK/"change_direction_round145_report_readback_2026-11-01.json"
    final, readback = load(final_path), load(readback_path)
    assert final["status"] == "PASS_FINAL_READBACK"
    assert readback["status"] == "PASS_REPORT_AND_FINAL_SOURCE_READBACK"
    hashes = dict(readback["source_hashes"])
    hashes_readback(hashes)
    folder = WORK/"change_direction_round145_2026-11-01"
    rows, folds = load(folder/"predictions.json"), load(folder/"folds.json")
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    models = list(folds[0]["schemes"])
    assert len(models) == 4
    names = ["market", "round94_best"]
    for name in models:
        names.extend([name, name+"_market25", name+"_round94_25",
                      name.replace("market_earlystop145_", "market_tree143_")])
    assert len(set(names)) == 18
    rank, pair_checks = {}, 0
    for name in names:
        counts = Counter(max(range(3), key=lambda c: r["arms"][name][c]) for r in rows)
        scores = []
        for c in range(3):
            a, checks = auc(rows, name, c)
            scores.append(a)
            pair_checks += checks
        rank[name] = {"auc_home_draw_away": scores,
                      "prediction_counts_home_draw_away": [counts[c] for c in range(3)],
                      "mean_probability_home_draw_away": [
                          math.fsum(r["arms"][name][c] for r in rows)/258 for c in range(3)]}
    index = {r["id"]: r for r in rows}
    pool = {r["id"]: r for r in load(folder/"features.json")}
    transfer, nll_checks = {}, 0
    for name in models:
        records = []
        for fold in folds:
            meta = fold["schemes"][name]
            assert meta["learned"]
            validation = [pool[k] for k in meta["validation_ids"]]
            weights = [.25 if r["season"] == "2025" else 1. for r in validation]
            losses = {}
            for checkpoint in meta["validation_checkpoints"]:
                assert len(checkpoint["probabilities"]) == len(validation)
                loss = math.fsum(-w*math.log(p[r["label"]]) for w, p, r in
                                zip(weights, checkpoint["probabilities"], validation))/math.fsum(weights)
                assert abs(loss-checkpoint["weighted_nll"]) < 1e-12
                losses[checkpoint["steps"]] = loss
                nll_checks += 1
            selected = meta["selected_steps"]
            assert selected == min(meta["validation_checkpoints"],
                                   key=lambda q: (q["weighted_nll"], q["steps"]))["steps"]
            validation_gain = losses[0]-losses[selected]
            assert validation_gain >= -1e-12
            targets = [index[k] for k in fold["target_ids"]]
            target_gain_sum = math.fsum(
                math.log(r["arms"][name][r["label"]])-math.log(r["arms"]["market"][r["label"]])
                for r in targets)
            records.append({"date": fold["date"], "league": fold["league"],
                            "selected_steps": selected, "targets": len(targets),
                            "validation_current_rows": meta["validation_current_rows"],
                            "validation_nll_gain_vs_market": validation_gain,
                            "target_nll_gain_sum_vs_market": target_gain_sum,
                            "target_nll_gain_mean_vs_market": target_gain_sum/len(targets)})
        grouped = {}
        for group, selected_records in {
                "all": records,
                "validation_old_only": [q for q in records if not q["validation_current_rows"]],
                "validation_contains_current": [q for q in records if q["validation_current_rows"]],
                "selected_zero": [q for q in records if not q["selected_steps"]],
                "selected_positive": [q for q in records if q["selected_steps"]]}.items():
            targets = sum(q["targets"] for q in selected_records)
            grouped[group] = {"folds": len(selected_records), "targets": targets,
                "target_nll_gain_mean_vs_market": math.fsum(
                    q["target_nll_gain_sum_vs_market"] for q in selected_records)/targets if targets else None,
                "validation_nll_gain_mean_by_fold": math.fsum(
                    q["validation_nll_gain_vs_market"] for q in selected_records)/len(selected_records)
                    if selected_records else None}
        transfer[name] = {"groups": grouped, "by_fold": records}
    assert nll_checks == 4*88*6
    lines = ["# 第145轮：历史选轮收益能否迁移", "",
             "完整258场、88个联赛/北京日折。以下为验收后的描述性诊断，"
             "不选阈值、不拼接联赛赢家、不改动任何预测，也不消除反复研究队列的选择偏差。",
             "AUC衡量各结果的排序；验证NLL收益为选定检查点相对0轮盘口，"
             "目标NLL收益为完整历史重拟合后相对盘口，正值表示改善。两段并非独立实验样本。",
             "", "| 方案 | 主胜AUC | 平局AUC | 客胜AUC | 主/平/客预测次数 |",
             "|---|---:|---:|---:|---|"]
    for name, q in rank.items():
        a, b, c = q["auc_home_draw_away"]
        counts = "/".join(map(str, q["prediction_counts_home_draw_away"]))
        lines.append(f"| {name} | {a:.6f} | {b:.6f} | {c:.6f} | {counts} |")
    lines += ["", "| 模型 | 分组 | 折 | 目标分母 | 验证NLL收益/折 | 目标NLL收益/场 |",
              "|---|---|---:|---:|---:|---:|"]
    for name, data in transfer.items():
        for group, q in data["groups"].items():
            def fmt(x):
                return "无样本" if x is None else f"{x:.6f}"
            lines.append(f"| {name} | {group} | {q['folds']} | {q['targets']} | "
                         f"{fmt(q['validation_nll_gain_mean_by_fold'])} | "
                         f"{fmt(q['target_nll_gain_mean_vs_market'])} |")
    lines += ["", f"独立检查：{pair_checks}个正负样本对与ROC梯形积分一致；"
              f"{nll_checks}组验证检查点加权NLL标量复算一致。", ""]
    stem = WORK/"change_direction_round145_transfer_diagnostic_2026-11-01"
    out, report = stem.with_suffix(".json"), stem.with_suffix(".md")
    assert not out.exists() and not report.exists()
    hashes.update({str(p): digest(p) for p in (Path(__file__).resolve(), final_path, readback_path)})
    hashes_readback(hashes)
    report.write_text("\n".join(lines))
    assert report.read_text() == "\n".join(lines)
    hashes[str(report)] = digest(report)
    save(out, {"status": "PASS_DESCRIPTIVE_TRANSFER_DIAGNOSTIC", "full_target_denominator": 258,
               "folds": 88, "pairwise_auc_checks": pair_checks, "weighted_nll_checks": nll_checks,
               "ranking": rank, "transfer": transfer, "source_hashes": hashes,
               "untouched_holdout": False, "production_activation": False,
               "threshold_selection": False})
    hashes_readback(hashes)
    print("TRANSFER145_PASS", pair_checks, nll_checks, flush=True)


if __name__ == "__main__":
    execute()
