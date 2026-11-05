"""Read-only attribution of joint OOF hit changes; never fit or activate models."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

import numpy as np

BASE = "complete_chain"
NAMES = ("market", "pool_NLL", "pool_Brier", "compact_NLL",
         "compact_Brier", "pool_NLL_calibrated", "selected")
COMPONENTS = ("complete_chain", "market", "style", "shots", "roster",
              "compact", "graph", "spectral_df10", "spectral_df30")
LABELS = ("主胜", "平局", "客胜")


def pick(r, name):
    return int(np.argmax(r["arms"][name]))


def stats(rows, name):
    p = np.array([r["arms"][name] for r in rows])
    y = np.array([r["label"] for r in rows])
    if not len(rows):
        return {"n": 0}
    top = p.argmax(axis=1)
    return {
        "n": len(rows), "hits": int((top == y).sum()),
        "nll": float(-np.log(p[np.arange(len(y)), y]).mean()),
        "brier": float(np.square(p-np.eye(3)[y]).sum(axis=1).mean()),
        "actual_counts": np.bincount(y, minlength=3).tolist(),
        "pick_counts": np.bincount(top, minlength=3).tolist(),
        "mean_probabilities": p.mean(axis=0).tolist(),
        "class_hits": [int(((y == k) & (top == k)).sum()) for k in range(3)],
    }


def compare(rows, name, base=BASE):
    details, groups = [], {}
    for r in rows:
        b, a, y = pick(r, base), pick(r, name), r["label"]
        bp, ap = r["arms"][base], r["arms"][name]
        group = ("unchanged" if b == a else
                 "gain" if a == y else "loss" if b == y else "both_wrong")
        delta = math.log(bp[y]/ap[y])
        margin = sorted(bp, reverse=True)[0]-sorted(bp, reverse=True)[1]
        item = {"id": r["id"], "date": r["date"], "league": r["league"],
                "label": y, "baseline_pick": b, "candidate_pick": a,
                "baseline_probability": bp, "candidate_probability": ap,
                "baseline_top_margin": margin, "group": group,
                "nll_delta": delta}
        details.append(item)
        g = groups.setdefault(group, {"n": 0, "nll_delta_sum": 0.})
        g["n"] += 1
        g["nll_delta_sum"] += delta
    for g in groups.values():
        g["nll_delta_per_all_rows"] = g["nll_delta_sum"]/len(rows)
    changed = [r for r in details if r["group"] != "unchanged"]
    return {
        "baseline": stats(rows, base), "candidate": stats(rows, name),
        "groups": groups, "changed_rows": changed,
        "transitions": dict(Counter(
            f'{LABELS[r["baseline_pick"]]}→{LABELS[r["candidate_pick"]]}:{r["group"]}'
            for r in changed)),
        "draw_removed": [r for r in changed if r["baseline_pick"] == 1],
        "draw_added": [r for r in changed if r["candidate_pick"] == 1],
        "class_nll_delta_sum": [
            sum(r["nll_delta"] for r in details if r["label"] == k)
            for k in range(3)],
        "changed_baseline_margin_median": (
            float(np.median([r["baseline_top_margin"] for r in changed]))
            if changed else None),
    }


def run(work):
    source = work/"joint_oof_training_v2_2026-11-01"
    paths = [source/n for n in ("predictions.json", "folds.json",
                                "verified_metrics.json", "verification.json")]
    loaded = [json.loads(p.read_text()) for p in paths]
    rows, folds, verified, verification = loaded
    assert verification["status"] == "PASS_FULL_REFIT"
    targets = [r for r in rows if r["reference_target"]]
    assert len(targets) == 258
    index = {r["id"]: r for r in rows}
    fi = {(f["date"], f["league"]): f for f in folds}
    edges = 0
    for f in folds:
        for rid in f["training_ids"]+f["calibration_ids"]:
            assert index[rid]["date"] < f["date"]
            assert index[rid]["league"] == f["league"]
            edges += 1
    for r in rows:
        for p in r["arms"].values():
            assert len(p) == 3 and min(p) > 0 and abs(sum(p)-1) < 1e-10
    evidence = {"scope": "observed_postmatch_refetch_research",
                "production_activation": False,
                "current": {n: compare(targets, n) for n in NAMES}}
    for n in (BASE,)+NAMES:
        m = stats(targets, n)
        assert m["hits"] == verified[n]["hits"]
        assert round(m["nll"], 6) == verified[n]["nll"]
        assert round(m["brier"], 6) == verified[n]["brier"]
    evidence["by_league"] = {
        l: {n: compare([r for r in targets if r["league"] == l], n)
            for n in ("pool_NLL", "compact_Brier", "selected")}
        for l in sorted({r["league"] for r in targets})}
    evidence["by_month"] = {
        d: {n: stats([r for r in targets if r["date"][:7] == d], n)
            for n in (BASE, "pool_NLL", "selected")}
        for d in sorted({r["date"][:7] for r in targets})}
    evidence["season_fitted_only"] = {
        s: {n: stats([r for r in rows if r["season"] == s and r["joint_fitted"]], n)
            for n in (BASE,)+NAMES}
        for s in ("2025", "2026")}
    evidence["complete_fields"] = {
        n: stats([r for r in targets if r["market_fields_complete"]], n)
        for n in (BASE,)+NAMES}
    weights = {}
    selection = {}
    for league in evidence["by_league"]:
        rs = [r for r in targets if r["league"] == league]
        matrices = np.array([fi[r["date"], league]["models"]["pool_NLL"]["weights"]
                             for r in rs])
        weights[league] = {
            "target_weighted_mean": dict(zip(COMPONENTS, matrices.mean(axis=0).tolist())),
            "first": fi[rs[0]["date"], league]["models"]["pool_NLL"]["weights"],
            "last": fi[rs[-1]["date"], league]["models"]["pool_NLL"]["weights"]}
    for choice in sorted({r["choice"] for r in targets}):
        rs = [r for r in targets if r["choice"] == choice]
        active_folds = {(r["date"], r["league"]) for r in rs}
        history = []
        if choice != BASE:
            for key in sorted(active_folds):
                s = fi[key]["selection"]
                assert choice in s["qualified"]
                history.append({"date": key[0], "league": key[1], "n": s["n"],
                    "prior_net_hits": s["metrics"][choice]["hits"]-s["baseline"]["hits"],
                    "old_season_rows": sum(index[rid]["season"] == "2025"
                                           for rid in s["ids"])})
        selection[choice] = {"future": compare(rs, "selected"), "prior_windows": history}
    evidence["pool_weights"] = weights
    evidence["selection"] = selection
    pairs = {}
    for i, a in enumerate(COMPONENTS):
        for b in COMPONENTS[i+1:]:
            pa = np.array([r["arms"][a] for r in targets])
            pb = np.array([r["arms"][b] for r in targets])
            pairs[a+"|"+b] = {
                "same_top1": int((pa.argmax(axis=1) == pb.argmax(axis=1)).sum()),
                "draw_probability_max_abs_difference": float(abs(pa[:, 1]-pb[:, 1]).max()),
                "home_away_logratio_correlation": float(np.corrcoef(
                    np.log(pa[:, 0]/pa[:, 2]), np.log(pb[:, 0]/pb[:, 2]))[0, 1])}
    evidence["component_similarity"] = pairs
    evidence["calibration_vs_raw"] = compare(targets, "pool_NLL_calibrated", "pool_NLL")
    evidence["calibration_mean_by_league"] = {
        l: {"temperature": float(np.mean([
                fi[r["date"], l]["calibrators"]["pool_NLL"]["temperature"]
                for r in targets if r["league"] == l])),
            "bias": np.mean([fi[r["date"], l]["calibrators"]["pool_NLL"]["bias"]
                            for r in targets if r["league"] == l], axis=0).tolist()}
        for l in weights}
    out = work/"joint_hit_diagnosis_2026-11-01"
    out.mkdir(exist_ok=True)
    (out/"evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2)+"\n")
    c = evidence["current"]["pool_NLL"]
    lines = ["# 联合模型命中率未提升：逐场归因", "",
        "研究对象：重构完整链与第二轮联合OOF。258场已观察历史，非未触碰赛前验收。"
        "第94轮153/258不是本轮完整链143/258的数值基线。所有增减以下均相对143场。",
        "", "## 概率分布与主要风险", "",
        f"实际主/平/客数量：{c['baseline']['actual_counts']}。完整链预测数量："
        f"{c['baseline']['pick_counts']}；NLL融合预测数量：{c['candidate']['pick_counts']}。",
        f"完整链平均主/平/客概率：{c['baseline']['mean_probabilities']}；"
        f"NLL融合：{c['candidate']['mean_probabilities']}。",
        "真实平局63场，完整链只命中7场，NLL融合只命中5场。"
        "样本中平局占24.42%，概率排名第一的覆盖率远低于实际频率；"
        "这提示平局识别不足，不能据此直接强推平局阈值。",
        "融合平均平局概率25.01%与实际频率接近，因此主要问题是逐场分离与排序，"
        "并非总体平局概率必然偏低。平均校准看似合理也可能漏掉绝大多数平局。",
        "", "## 1. 概率损失改善主要发生在方向未变的比赛", "",
        "|改判分组|场数|NLL差值总和（负为改善）|折算全258场NLL差值|",
        "|---|---:|---:|---:|"]
    for g, m in c["groups"].items():
        lines.append(f"|{g}|{m['n']}|{m['nll_delta_sum']:.6f}|"
                     f"{m['nll_delta_per_all_rows']:.6f}|")
    lines += ["", "NLL/Brier优化正确结果的概率与整体分布，命中只看最大概率类别。"
        "概率移动未跨过排名边界就不会增加命中；跨过边界仍可能丢失原有正确方向。",
        f"改判方向与得失：{c['transitions']}。",
        f"改判场次原Top1优势中位数：{c['changed_baseline_margin_median']:.6f}。",
        "249场未改方向贡献NLL下降0.003661，9场改判合计使NLL上升0.000281；"
        "两者相加才得到整体下降0.003380。按真实结果拆分，约75.2%的净NLL改善"
        "来自客胜场次，但客胜命中净增2场仍被主胜净失1场、平局净失2场抵消。",
        "", "## 2. 平局压缩抵消主客方向改善", "",
        f"分结果命中：完整链{c['baseline']['class_hits']}，融合{c['candidate']['class_hits']}。",
        f"撤销平局{len(c['draw_removed'])}场，新增平局{len(c['draw_added'])}场。"
        "每场的三结果概率、原始优势、正确结果、改判方向和损失贡献均留在evidence.json。",
        "典型损失：意甲31642（2026-10-30，实际平局）的原主/平/客概率"
        "31.99%/34.13%/33.88%，融合变为34.57%/31.23%/34.20%，"
        "从正确平局翻成主胜；原优势仅0.25个百分点。西甲30806也从正确平局翻成主胜。",
        "style/shots/roster/compact/graph共用同一平局概率，源码位于"
        "research_complete_chain_oof.py的pd与blend。多分量增加主客差异，却没有提供"
        "五个独立的平局证据源；分量数量不能当作独立信息数量。",
        "上述五个分量的平局概率逐行完全相同；style与其余四个分量的"
        "主客对数比相关系数为0.941–0.974，Top1相同228–245/258场。"
        "这证实同质性，但还不能单独证明其全部特征无效。",
        "", "## 3. 联合模型仍主要依赖完整链及盘口", "",
        "|联赛|完整链平均权重|盘口平均权重|其余平均权重|融合净命中|紧凑Brier净命中|动态选择净命中|",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for l, w in weights.items():
        m = w["target_weighted_mean"]
        def net(n):
            x = evidence["by_league"][l][n]
            return x["candidate"]["hits"]-x["baseline"]["hits"]
        lines.append(f"|{l}|{m[BASE]:.4f}|{m['market']:.4f}|"
                     f"{1-m[BASE]-m['market']:.4f}|{net('pool_NLL')}|"
                     f"{net('compact_Brier')}|{net('selected')}|")
    lines += ["", "凸融合被非负权重和完整链收缩约束限制在已有概率的凸包内。"
        "紧凑模型以盘口作offset并约束残差，最终更接近盘口方向。"
        "这些约束有利于稳定性，但不能凭空补出分量尚未识别的平局/冷门信号。"
        "不能仅凭现有权重判定应放松正则；这需要前序窗口的独立消融验证。",
        "", "## 4. 历史局部合格没有稳定迁移到后续比赛", "",
        "|赛季（仅联合拟合合格行）|场数|完整链命中|融合命中|紧凑Brier命中|动态选择命中|",
        "|---|---:|---:|---:|---:|---:|"]
    for s, ms in evidence["season_fitted_only"].items():
        lines.append(f"|{s}|{ms[BASE]['n']}|{ms[BASE]['hits']}|"
                     f"{ms['pool_NLL']['hits']}|{ms['compact_Brier']['hits']}|"
                     f"{ms['selected']['hits']}|")
    lines += ["", "旧季与新季样本覆盖和时间阶段不同，上表属于迁移诊断，"
        "不能把赛季间差值全部归因于漂移。选择器最近80场窗口允许夹带旧季，"
        "只要求此前净增命中大于0，没有显著性/跨窗口稳定性门槛；"
        "多候选择优与窗口小增益存在选择噪声。此前每次合格的净命中和旧季占比"
        "逐折保存在selection中。",
        "紧凑Brier旧季653个拟合合格样本净增9场，当前258场净失9场；"
        "动态选择器启用紧凑Brier的50场中，新增2场、丢失6场，"
        "该分支净失4场，解释了选择器整体净失4场的主要来源。",
        "", "## 5. 校准并未补救排序，反而损害当前概率质量", "",
        f"原NLL融合142命中，校准后140命中；校准与原模型改判得失："
        f"{evidence['calibration_vs_raw']['transitions']}。",
        "温度主要改变概率锐度，类别偏置可以改变排序；这些参数是由此前候选OOF学习，"
        "不能保证当前分布仍适用。各联赛温度/类别偏置留在证据文件。"
        "本轮校准后NLL/Brier也变差，未形成上线理由。",
        "", "## 有依据的后续顺序", "",
        "1. 固定当前完整链参考与已观察研究口径，先审计独立平局信息："
        "平局对主客Top1的分离能力、真假平局撤销原因、历史前序窗口稳定性。"
        "不能直接对63场平局反向拟合规则。",
        "2. 对已有分量做联赛独立的增量信息/去冗余消融，重点检查是否能"
        "在原完整链错误且低优势的场次纠错，同时控制原正确场次损失。"
        "损失函数和正则调整只能在前序嵌套窗口决定。",
        "3. 校准与动态选择单独验收；要求跨前序窗口稳定净收益，"
        "报告配对区间、平局误报与丢失命中，再在新日期冻结验证。",
        "4. 新赛季继续逐日滚动检验，禁止把258场再调优所得成绩称为独立提升。",
        "", "## 核验与结论边界", "",
        f"逐行概率、命中/NLL/Brier与既有独立指标一致；{edges}条此前日依赖重新核验。"
        "完整盘口转化字段子集256行单列在complete_fields，缺2行不是隐去的分母。",
        "NLL融合准确率差95%配对日期区间为"
        f"{verified['pool_NLL']['paired_day_accuracy_delta95']}（比例单位），覆盖零。"
        "当前只能确认没有观测到命中提升，不能判定真实效果必然下降。",
        "[完整逐场证据](evidence.json)。"]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    audit = {"status": "PASS_DIAGNOSIS_READBACK", "rows": len(rows),
             "targets": len(targets), "prior_day_edges": edges,
             "source_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in paths+[Path(__file__)]},
             "output_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in (out/"report.md", out/"evidence.json")}}
    (out/"verification.json").write_text(json.dumps(audit, indent=2)+"\n")
    print(json.dumps({"groups": c["groups"], "transitions": c["transitions"],
                      "weights": weights, "season": evidence["season_fitted_only"],
                      "selected": {k: v["future"]["groups"] for k, v in selection.items()}},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=Path(__file__).resolve().parents[3])
    run(parser.parse_args().work.resolve())
