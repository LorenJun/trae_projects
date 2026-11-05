"""Independent metrics and report for fixed joint OOF training."""
import argparse
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research.research_complete_chain_oof import load, digest
from scripts.research_change_three_seasons import save
from scripts.research_market_direction_residual import metrics


def run(work):
    out = work/"joint_oof_training_v2_2026-11-01"
    verification = load(out/"verification.json")
    assert verification["status"] == "PASS_FULL_REFIT"
    rows = load(out/"predictions.json")
    targets = [r for r in rows if r["reference_target"]]
    index = {r["id"]: r for r in rows}
    for f in load(out/"folds.json"):
        for rid in f["training_ids"]+f["calibration_ids"]:
            assert index[rid]["date"] < f["date"] and index[rid]["league"] == f["league"]
    names = list(load(out/"summary.json")["current_258"]["overall"])
    measured = {}
    for name in names:
        cm = [[0]*3 for _ in range(3)]
        nll = brier = 0.
        gain = lost = 0
        byday = {}
        for r in targets:
            p = r["arms"][name]
            pick = max(range(3), key=lambda k:p[k])
            cm[r["label"]][pick] += 1
            nll -= math.log(p[r["label"]])
            brier += sum((v-int(k == r["label"]))**2 for k,v in enumerate(p))
            base = max(range(3), key=lambda k:r["arms"]["complete_chain"][k]) == r["label"]
            good = pick == r["label"]
            gain += int(good and not base)
            lost += int(base and not good)
            byday.setdefault(r["date"], []).append(int(good)-int(base))
        m = metrics(targets, name)
        assert cm == m["confusion_actual_rows"]
        assert round(nll/258, 6) == m["nll"] and round(brier/258, 6) == m["brier"]
        assert m == load(out/"summary.json")["current_258"]["overall"][name]
        rng = np.random.default_rng(731)
        days = list(byday)
        boot = []
        for _ in range(3000):
            draw = [v for i in rng.integers(0,len(days),len(days)) for v in byday[days[i]]]
            boot.append(np.mean(draw))
        measured[name] = {**m, "gain":gain,"loss":lost,
                          "paired_day_accuracy_delta95":np.quantile(boot,[.025,.975]).tolist()}
    selected_counts = {}
    for r in targets:
        selected_counts[r["choice"]] = selected_counts.get(r["choice"],0)+1
    save(out/"verified_metrics.json",measured)
    lines = ["# 联合胜平负模型第二轮训练结果","",
        "已完成四个固定联合模型及各自校准模型的1433行逐日训练，按五个联赛独立，"
        "严格排除目标北京时间当天与未来数据。全量重新拟合核验通过。",
        "", "## 风险与结论","",
        "本轮没有提高当前258场命中数。NLL融合概率质量较重构完整链改善，"
        "平局误报减少，但平局命中也减少。动态选择器在此前样本合格后启用的候选，"
        "仍在当前样本净失命中，说明历史局部净收益不能保证未来收益。"
        "所有方案保留研究资格，不激活生产。",
        "", "## 完整对照","",
        "|方案|命中/258|准确率|NLL|Brier|平局命中/误报|新增/丢失命中|",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for name,m in measured.items():
        lines.append(f"|{name}|{m['hits']}|{m['accuracy']:.2f}%|{m['nll']:.6f}|"
            f"{m['brier']:.6f}|{m['draw_hits']}/{m['draw_false_positives']}|{m['gain']}/{m['loss']}|")
    lines += ["","## 模型与分母","",
        "凸概率融合权重非负且和为1。紧凑三分类采用18项概率对数比及市场偏置，"
        "同时学习主胜、平局、客胜；分别使用NLL和Brier目标。"
        "校准仅使用此前候选实际OOF，学习温度和类别偏置。固定参数不根据当前成绩搜索。",
        f"全量1433行，联合模型拟合资格{verification['joint_fitted_rows']}行，"
        f"其余{1433-verification['joint_fitted_rows']}行保留完整链参考；"
        "完整链基础OOF冷启动219行不进入训练。当前258行均保留；盘口转化字段完整子集256行单列。",
        "本轮重构完整链143/258不是原第94轮153/258的数值复现；不能把二者视为同一个模型。",
        f"动态选择次数：{selected_counts}。",
        "", "## 核验与限制","",
        f"完整重新拟合{verification['folds']}个联赛日期折；"
        f"目标后验污染{verification['target_pollution']}行检查；"
        f"梯度坐标{verification['gradient_coordinates']}个；"
        f"独立标量概率{verification['scalar_probabilities']}次；"
        f"训练/校准此前依赖{verification['prior_training_edges']}条。",
        "预测与原始指标逐行读取比对、概率归一及源码/输入散列核验通过。"
        "训练输出最新五联赛参数及校准器，未替换上一轮冻结配置。",
        "数据为赛后补抓历史研究，258场已反复观察，不能称为未观察赛前验收。"
        "减少概率损失但未改善命中，只能保留概率质量研究信号，不承诺实际提升。",
        "", "## 产物","",
        "[训练方法](../joint_oof_training_v2_method_2026-11-01.md)、"
        "[逐行预测](predictions.json)、[训练及校准依赖](folds.json)、"
        "[最新模型参数](trained_models.json)、[全量重拟合核验](verification.json)、"
        "[独立指标](verified_metrics.json)、[各联赛与月份分布](summary.json)。",
        "来源为上一轮已核验完整链OOF，来源及源码散列见source_hashes.json。"]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    save(out/"report_verification.json",{
        "status":"PASS_INDEPENDENT_METRICS","rows":1433,"targets":258,
        "metric_groups":len(measured),"selected_counts":selected_counts,
        "production_activation":False,
        "source_hashes":{str(p):digest(p) for p in (
            Path(__file__),out/"report.md",out/"verified_metrics.json",out/"verification.json")}})
    print("PASS_INDEPENDENT_METRICS",len(measured),selected_counts,flush=True)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work",type=Path,default=ROOT.parent)
    run(p.parse_args().work.resolve())
