"""独立标量复核残差产物、逐日身份与分支不变量，并输出统一报告。"""
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research.research_incumbent_residual import save


def execute(work):
    folders = [work/"incumbent_residual_2026-11-01",
               work/"incumbent_ablation_2026-11-01_draw_only",
               work/"incumbent_ablation_2026-11-01_direction_only"]
    rows = json.loads((folders[0]/"predictions.json").read_text())
    identity = {r["id"]: r for r in rows}
    counts = {"prior_identities": 0, "scalar_metric_groups": 0,
              "draw_probability_invariants": 0, "conditional_direction_invariants": 0}
    hashes, lines = {}, [
        "# 昨日完整链的残差优化复核（2026-11-01）", "",
        "当前最佳完整研究链仍为153/258（59.30%）。本轮没有准确率提升，保留昨日基准；"
        "49.61%是另一条12特征研究链，不能当作本项目最佳成绩。",
        "", "基准平均主/平/客概率为44.02%/24.21%/31.77%；真实平局63场，命中8场，"
        "漏判55场，误报3场。真实非平局主客方向错误49场，另有1场非平局方向正确却选平。",
        "", "所有方案使用同一258场、88个联赛日折。本轮新增拟合只用目标北京日之前、"
        "同联赛的当前赛季实际round94预测误差；未把旧季盘口概率当作round94历史预测。",
        "每个二元分支至少12行且两类齐全，固定L2为0.3/3，40行先验收缩，logit修正限幅0.35。",
        "可选开关要求至少20条更早预测、历史净增命中且NLL不劣；不足保留基准且计入分母。",
        "", "| 实验 | 方案 | 命中 | 准确率 | NLL | Brier | 新增/丢失 | 平局命中/误报 |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for folder in folders:
        loaded = json.loads((folder/"predictions.json").read_text())
        summary = json.loads((folder/"summary.json").read_text())
        policy = json.loads((folder/"policy.json").read_text())
        assert json.loads((folder/"verification.json").read_text())["status"] == "PASS"
        assert set(identity) == {r["id"] for r in loaded} and len(loaded) == 258
        for path, expected in json.loads((folder/"source_hashes.json").read_text()).items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == expected
        seen = []
        for f in json.loads((folder/"folds.json").read_text()):
            for rid in f["training_ids"]:
                assert identity[rid]["date"] < f["date"] and identity[rid]["league"] == f["league"]
                counts["prior_identities"] += 1
            for rid in f["target_ids"]:
                assert identity[rid]["date"] == f["date"] and identity[rid]["league"] == f["league"]
                seen.append(rid)
            for m in f["models"].values():
                for head in m.values():
                    if head:
                        assert set(head["training_ids"]) <= set(f["training_ids"])
            for gate in f["gates"].values():
                assert all(identity[k]["date"] < f["date"] and identity[k]["league"] == f["league"]
                           for k in gate["prior_prediction_ids"])
        assert len(seen) == len(set(seen)) == 258
        for arm, m in summary["overall"].items():
            confusion = [[0]*3 for _ in range(3)]
            ll, bs = [], []
            for r in loaded:
                p, y = r["arms"][arm], r["label"]
                top = max(range(3), key=lambda k:p[k])
                confusion[y][top] += 1
                ll.append(-math.log(p[y]))
                bs.append(sum((p[k]-int(k == y))**2 for k in range(3)))
                b = r["arms"]["round94_best"]
                if policy.get("active_head") == "home_given_not_draw":
                    assert abs(p[1]-b[1]) < 1e-14
                    counts["draw_probability_invariants"] += 1
                if policy.get("active_head") == "draw":
                    assert abs(p[0]/p[2]-b[0]/b[2]) < 1e-12
                    counts["conditional_direction_invariants"] += 1
            assert confusion == m["confusion"]
            assert abs(sum(ll)/258-m["nll"]) < 1e-12
            assert abs(sum(bs)/258-m["brier"]) < 1e-12
            assert sum(confusion[k][k] for k in range(3)) == m["hits"]
            counts["scalar_metric_groups"] += 1
            c = summary["changes"][arm]
            lines.append(f"| {folder.name.replace('incumbent_', '')} | {arm} | {m['hits']}/258 | "
                         f"{m['accuracy']:.2%} | {m['nll']:.6f} | {m['brier']:.6f} | "
                         f"{len(c['gained_ids'])}/{len(c['lost_ids'])} | "
                         f"{m['draw_hits']}/{m['draw_false_alarms']} |")
        for p in folder.glob("*.json"):
            hashes[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    lines += ["", "联合修正最好149场，比基准新增2场、丢失6场；单独平局和方向修正最好均151场。",
              "平局单头的弱正则历史开关保持153场、NLL略降，但Brier略升、平局误报增加，"
              "因此不能称为可靠提升。没有按目标标签拼接联赛赢家。",
              "", "平局统计纠错：基准混淆矩阵为[[101,0,17],[39,8,16],[30,3,44]]，平局命中"
              "必须取实际平局行/预测平局列的8。后续第160轮评估器原先只输出预测分布，缺少"
              "draw_hits字段；本轮补齐混淆矩阵、命中、漏判和误报字段。缺失字段不能解释为0，"
              "已有冻结制品保持原样，以本报告的逐场复算为补充证据。",
              "", "基准联赛准确率：英超27/50=54.00%，西甲43/69=62.32%，意甲35/60=58.33%，"
              "德甲21/36=58.33%，法甲27/43=62.79%。",
              "", "完成全部逐折重拟合、目标赛果污染检查、数值梯度检查；本审计独立核验训练身份、"
              "标量NLL/Brier、完整分母与分支不变量。该队列此前已多轮研究，不能作为未经观察的"
              "新测试集，更不能冒称线上赛前冻结准确率；本轮不激活生产模型。", "",
              "重现：在europe_leagues运行scripts/research/research_incumbent_residual.py和"
              "research_incumbent_branch_ablation.py，分别指定源目录和新输出目录；添加--verify逐折复核。",
              "运行scripts/research/research_incumbent_audit.py进行独立标量复核。", ""]
    (folders[0]/"report.md").write_text("\n".join(lines))
    save(folders[0]/"independent_audit.json", {"status": "PASS", **counts, "source_hashes": hashes})
    print(json.dumps(counts))


if __name__ == "__main__":
    execute(ROOT.parent)
