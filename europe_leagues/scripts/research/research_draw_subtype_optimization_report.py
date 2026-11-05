"""平局分型优化的独立混淆矩阵、分型排序与得失审计报告。"""
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research.research_draw_subtype_features import BASE, LEAGUES


def execute(work):
    out = work/"draw_subtype_optimization_2026-11-01"
    rows = json.loads((out/"predictions.json").read_text())
    summary = json.loads((out/"summary.json").read_text())
    verification = json.loads((out/"verification.json").read_text())
    assert verification["status"] == "PASS"
    assert len(rows) == len({r["id"] for r in rows}) == 258
    for p, digest in json.loads((out/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    names = list(summary["overall"])
    checked = 0
    for pool, section in [(rows, summary["overall"]),
                          ([r for r in rows if r["complete"]], summary["complete_256"]),
                          *[([r for r in rows if r["league"] == l], summary["by_league"][l])
                            for l in LEAGUES]]:
        for n in names:
            matrix = [[0]*3 for _ in range(3)]
            for r in pool:
                matrix[r["label"]][max(range(3), key=lambda k: r["arms"][n][k])] += 1
            s = section[n]
            assert matrix == s["confusion"]
            assert sum(matrix[i][i] for i in range(3)) == s["hits"]
            assert matrix[0][1]+matrix[2][1] == s["draw_false_alarms"]
            assert abs(math.fsum(-math.log(r["arms"][n][r["label"]]) for r in pool)/
                       len(pool)-s["nll"]) < 1e-12
            assert abs(math.fsum(math.fsum((r["arms"][n][k]-int(r["label"] == k))**2
                                          for k in range(3)) for r in pool)/
                       len(pool)-s["brier"]) < 1e-12
            pos = [r["arms"][n][1] for r in pool if r["goals"] == [1, 1]]
            neg = [r["arms"][n][1] for r in pool if r["label"] != 1]
            if pos and neg:
                wins = math.fsum(1. if p>q else .5 if p==q else 0. for p in pos for q in neg)
                assert abs(wins/(len(pos)*len(neg))-s["one_one_auc"]) < 1e-12
            assert s["one_one_hits"] == sum(
                r["goals"] == [1, 1] and max(range(3), key=lambda k: r["arms"][n][k]) == 1
                for r in pool)
            checked += 1
    for n in names:
        gain, loss = [], []
        for r in rows:
            base = max(range(3), key=lambda k: r["arms"][BASE][k]) == r["label"]
            candidate = max(range(3), key=lambda k: r["arms"][n][k]) == r["label"]
            if candidate and not base:
                gain.append(r["id"])
            if base and not candidate:
                loss.append(r["id"])
        assert summary["changes"][n] == {"gained_ids": gain, "lost_ids": loss}
    qualified = [n for n, q in summary["qualification"].items() if all(q.values())]
    assert not qualified
    lines = ["# 平局分型优化首轮结果（2026-11-01）", "",
             "已实现并完成8组固定候选的联赛独立逐日前序训练。"
             "补入1:1规则并训练四分类分型后，一组候选新增命中1场1:1，"
             "但误报或排序门仍未通过；本轮没有符合全部要求的上线方案。", "",
             "## 结果与风险", "",
             "相对153/258基准，四分类50%融合、L2=3取得154/258（59.69%），"
             "平局命中8→9、1:1命中2→3，无原命中丢失；误报3→4，"
             "1:1排序AUC从0.6213降至0.5623。该候选在3联赛NLL/Brier双项改善，"
             "整体NLL/Brier也改善，但不能凭新增一场就发布。", "",
             "扩充规则的二分类最高仍155/258，平局命中11场、1:1命中3场，"
             "误报增至6场并损失1场原主胜命中，NLL略退步。"
             "这不优于上一轮155/258且误报4场的候选。", "",
             "四分类强收缩L2=12、50%融合保持153/258与误报3场，"
             "NLL 0.963128→0.957938、Brier 0.571365→0.567821，"
             "但平局命中与1:1命中均未增加，不能称漏判修复成功。", "",
             "## 固定8组完整对照", "",
             "| 方案 | 命中/258 | 平局命中/误报 | 1:1命中/26 | 1:1 AUC | NLL | Brier |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    labels = {"round94_best": "原基准", "previous_draw_head": "上一轮候选",
              "augmented_half": "扩充规则二分类50%",
              "subtype_half": "四分类总平局50%", "subtype_full": "四分类总平局100%",
              "one_one_replace_half": "仅替换1:1质量50%"}
    for n, s in summary["overall"].items():
        if n in labels:
            label = labels[n]
        else:
            mode, ridge = n.rsplit("_ridge", 1)
            label = f"{labels[mode]} / L2={ridge}"
        lines.append(f'| {label} | {s["hits"]} | {s["draw_hits"]}/{s["draw_false_alarms"]} | '
                     f'{s["one_one_hits"]} | {s["one_one_auc"]:.4f} | '
                     f'{s["nll"]:.6f} | {s["brier"]:.6f} |')
    lines += ["", "## 新增命中与误报", ""]
    focus = "subtype_half_ridge3.0"
    fp = [r for r in rows if r["label"] != 1 and
          max(range(3), key=lambda k: r["arms"][focus][k]) == 1 and
          max(range(3), key=lambda k: r["arms"][BASE][k]) != 1]
    fi = {r["id"]: r for r in rows}
    for rid in summary["changes"][focus]["gained_ids"]:
        r = fi[rid]
        b, c = r["arms"][BASE], r["arms"][focus]
        lines.append(f'- 新增1:1命中：{rid} {r["home"]}–{r["away"]}，'
                     f'平局概率{b[1]:.2%}→{c[1]:.2%}，'
                     f'平局领先第二名{(c[1]-max(c[0],c[2]))*100:.4f}个百分点。')
    for r in fp:
        lines.append(f'- 新增误报：{r["id"]} {r["home"]}–{r["away"]}，'
                     f'实际{r["goals"][0]}:{r["goals"][1]}。')
    lines += ["", "## 完整盘口字段子集", "",
              "缺亚盘终盘特征的15行排除训练；目标30826、32271两场返回原基准，"
              "258是完整研究队列分母，不冒称258场三盘字段完整。"
              "独立报告256场完整字段子集：", "",
              "| 方案 | 命中/256 | 平局命中/误报 | NLL | Brier |",
              "|---|---:|---:|---:|---:|"]
    for n in [BASE, "previous_draw_head", focus, "subtype_half_ridge12.0"]:
        s = summary["complete_256"][n]
        lines.append(f'| {n} | {s["hits"]} | {s["draw_hits"]}/{s["draw_false_alarms"]} | '
                     f'{s["nll"]:.6f} | {s["brier"]:.6f} |')
    lines += ["", "## 实际修改与验证", "",
              "新增总平局与1:1旧季合格规则并集、四分类softmax训练、"
              "仅替换1:1质量的归一化路径。旧季权重0.25、本季权重1，"
              "两档L2与融合方案运行前固定，模型联赛独立、训练排除目标北京日。",
              "原Top1平局保留原概率，包括原误报；其他场次保留主客条件比例。"
              "当前目标赛后比分/xG不进入预测。训练历史比分仅用于更早已完赛样本标签。",
              f'重复拟合及读回核验通过：{verification["prior_relationships"]}项严格前日关系、'
              f'{verification["target_mutations"]}次目标后验字段污染检查、'
              f'{verification["scalar_predictions"]}次独立标量预测、'
              f'{verification["gradient_coordinates"]}个梯度坐标。'
              f'报告另独立核验{checked}组总体/完整字段子集/联赛指标及全部得失ID。', "",
              "## 后续优化方向", "",
              "本轮已确认：单纯补入1:1分桶或做Poisson分型融合，尚不能同时降低漏判和误报。"
              "后续应检验只用本季真实前序OOF误差的1:1门控与校准，避免把旧季市场残差"
              "视为当前完整链误差；规则门需仅凭目标日前收益与概率质量决定，"
              "不能按本批新增命中倒推阈值。", "",
              "当前没有激活新生产模型；原始统计、固定方案与源文件散列均保留。"
              "本队列已多轮观察，任何研究增益仍需未来未观察的赛前冻结验收。", ""]
    (out/"report.md").write_text("\n".join(lines))
    audit = {"status": "PASS", "independent_metric_groups": checked,
             "qualified_candidates": qualified, "production_activation": False,
             "report_sha256": hashlib.sha256((out/"report.md").read_bytes()).hexdigest(),
             "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    save = lambda p, d: p.write_text(json.dumps(d, ensure_ascii=False, indent=2)+"\n")
    save(out/"report_audit.json", audit)
    print(json.dumps(audit, ensure_ascii=False))


if __name__ == "__main__":
    execute(ROOT.parent)
