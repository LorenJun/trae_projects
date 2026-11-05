"""独立标量复算三条优化试验，生成可复查的统一报告。"""
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research.research_incumbent_residual import save


def execute(work):
    folders = [work/"incumbent_local_evidence_2026-11-01",
               work/"incumbent_local_switch_2026-11-01",
               work/"incumbent_market_recovery_2026-11-01"]
    names = ["相似概率/攻防误差", "同类分歧净收益替换", "真实盘口概率回收"]
    lines = [
        "# 完整研究链的局部证据与盘口回收优化", "",
        "## 实验结果", "",
        "2026-11-01，本轮三条试验均使用同一258场完整研究队列、31个北京比赛日、"
        "88个联赛日折。最佳完整研究链仍为153/258（59.30%）；本轮没有准确率提升。"
        "所有新方案不激活生产，不更新线上准确率指针。", "",
        "基准平均主/平/客概率44.02%/24.21%/31.77%，实际主/平/客118/63/77场。"
        "基准各类命中101/8/44场，平局漏判55场、误报3场。", "",
        "| 实验 | 固定方案 | 命中 | NLL | Brier | 新增/丢失 |",
        "|---|---|---:|---:|---:|---:|",
        "| 原完整链 | round94_best | 153/258 | 0.963128 | 0.571365 | 0/0 |",
    ]
    hashes, details, checks = {}, {}, {
        "scalar_metric_groups":0, "prior_identity_checks":0, "targets_exactly_once":0}
    for folder, title in zip(folders, names):
        rows = json.loads((folder/"predictions.json").read_text())
        summaries = json.loads((folder/"summary.json").read_text())
        receipt = json.loads((folder/"verification.json").read_text())
        assert receipt["status"] == "PASS"
        identity = {r["id"]:r for r in rows}
        assert len(rows) == len(identity) == 258
        seen = []
        for f in json.loads((folder/"folds.json").read_text()):
            for rid in f.get("training_ids", f.get("selection_ids", [])):
                assert identity[rid]["date"] < f["date"] and identity[rid]["league"] == f["league"]
                checks["prior_identity_checks"] += 1
            for rid in f["target_ids"]:
                assert identity[rid]["date"] == f["date"] and identity[rid]["league"] == f["league"]
                seen.append(rid)
        assert len(seen) == len(set(seen)) == 258 and set(seen) == set(identity)
        checks["targets_exactly_once"] += len(seen)
        for arm, s in summaries["overall"].items():
            matrix = [[0]*3 for _ in range(3)]
            ll, bs, gained, lost = [], [], [], []
            for r in rows:
                p, y = r["arms"][arm], r["label"]
                top = max(range(3), key=lambda k:p[k])
                baseline = max(range(3), key=lambda k:r["arms"]["round94_best"][k])
                matrix[y][top] += 1
                ll.append(-math.log(p[y]))
                bs.append(math.fsum((p[k]-int(k == y))**2 for k in range(3)))
                if top == y and baseline != y:
                    gained.append(r["id"])
                if top != y and baseline == y:
                    lost.append(r["id"])
            assert matrix == s["confusion"] and sum(matrix[k][k] for k in range(3)) == s["hits"]
            assert abs(math.fsum(ll)/258-s["nll"]) < 1e-12
            assert abs(math.fsum(bs)/258-s["brier"]) < 1e-12
            assert gained == summaries["changes"][arm]["gained_ids"]
            assert lost == summaries["changes"][arm]["lost_ids"]
            checks["scalar_metric_groups"] += 1
            if arm != "round94_best":
                lines.append(f"| {title} | {arm} | {s['hits']}/258 | {s['nll']:.6f} | "
                             f"{s['brier']:.6f} | {len(gained)}/{len(lost)} |")
        for path, expected in json.loads((folder/"source_hashes.json").read_text()).items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == expected
        details[title] = {"summary":summaries, "verification":receipt}
        for path in folder.glob("*.json"):
            hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    switch_rows = json.loads((folders[1]/"predictions.json").read_text())
    candidates = ("round94_best", "market", "recent_poisson", "round22_best")
    oracle = sum(any(max(range(3), key=lambda k:r["arms"][arm][k]) == r["label"]
                     for arm in candidates) for r in switch_rows)
    assert oracle == 169
    lines += [
        "", "## 方法与边界", "",
        "相似样本试验仅消费实际round94在当前赛季更早日期的预测概率与已完赛标签，"
        "同联赛隔离。使用固定概率距离，或概率与8项攻防状态的等权距离；"
        "高斯核不把稀疏样本权重重新放大。至少12条历史、有效样本量至少8，"
        "以10/30固定伪计数向无修正收缩，概率乘数log值限幅0.35。"
        "选择器要求至少20条更早预测、净增命中且NLL/Brier不劣。", "",
        "局部替换只比较预先固定的盘口、近期Poisson和round22三个候选，"
        "不扫描其他150个历史方案。只消费与目标相同有序主/平/客分歧的更早样本；"
        "恰好一个模型正确才计入决定性对，双方都错不贡献收益。"
        "至少3个决定性对且有效样本量至少3，Beta(2,2)先验，固定0.6/0.7门槛。"
        "所有门槛都未放行改判，因此153场是原样保留，不能称新模型提升。", "",
        "盘口回收预先固定10%/25%/50%对数池，不按目标标签选择比例。"
        "历史选择器要求至少20条同联赛更早预测、命中不低且NLL/Brier不差。"
        "选择后的151场较基准仍少2场，概率指标轻微改善不足以通过准确率验收。", "",
        "## 得失与下一步依据", "",
        "局部概率与攻防修正的最佳固定方案150场，新增1场、丢失4场，"
        "平局仍只命中8场、误报升至9场。当前相似样本对平局没有提供额外有效识别。", "",
        "固定10%盘口回收150场，平局命中降为7场；50%回收142场，"
        "平局命中仅2场。提高盘口权重能改善总体概率损失，但会压制原有平局判断。", "",
        f"四个原始概率候选的事后正确结果覆盖为{oracle}/258（65.50%），"
        "这使用目标标签，仅用于诊断候选容量，禁止当作实际模型成绩或逐场选优规则。"
        "在实际前序证据门控中，同类分歧大部分样本不足，满足样本条件的分组也未显示"
        "足够替换收益。应优先补充合格的历史完整链样本外预测，"
        "并以新的未观察赛前冻结队列验证；旧季盘口不能冒称该链历史OOF。", "",
        "该258场已用于多轮研究。严格日期隔离防止训练读取目标赛果，"
        "但不消除反复观察整个研究队列造成的方案选择偏差。"
        "不将本轮成绩冒称未触碰测试集或线上赛前准确率。", "",
        "## 核验与来源", "",
        "每条实验完整重算并核对源散列。相似样本采用独立标量核权重、"
        "有效样本量、观察/期望计数和概率；替换门控独立核对决定性对与候选选择；"
        "盘口回收用独立幂乘表达式核对概率。本报告再独立标量计算混淆矩阵、"
        "NLL/Brier、逐场新增/丢失与完整队列日期身份。", "",
        "[原始258场完整链概率](computer:///Users/bytedance/trae_projects/change_direction_round139_2026-11-01/predictions.json)", "",
        "[局部概率修正逐场结果](computer:///Users/bytedance/trae_projects/incumbent_local_evidence_2026-11-01/predictions.json)", "",
        "[同类分歧替换逐场证据](computer:///Users/bytedance/trae_projects/incumbent_local_switch_2026-11-01/folds.json)", "",
        "[盘口回收逐场结果](computer:///Users/bytedance/trae_projects/incumbent_market_recovery_2026-11-01/predictions.json)", "",
        "[统一独立审计](computer:///Users/bytedance/trae_projects/incumbent_local_optimization_audit_2026-11-01.json)", "",
        "复现入口：scripts/research/research_incumbent_local_evidence.py、"
        "research_incumbent_local_switch.py、research_incumbent_market_recovery.py；"
        "指定--source为原始round139目录、--output为新目录，生成后添加--verify逐场复核。"
        "本报告由research_incumbent_local_report.py独立复算生成。", "",
    ]
    save(work/"incumbent_local_optimization_audit_2026-11-01.json",
         {"status":"PASS", **checks, "oracle_diagnostic_only":oracle,
          "source_hashes":hashes, "experiments":details})
    (work/"incumbent_local_optimization_2026-11-01.md").write_text("\n".join(lines))
    print(json.dumps(checks))


if __name__ == "__main__":
    execute(ROOT.parent)
