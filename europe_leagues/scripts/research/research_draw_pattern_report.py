"""平局数据变化与定向优化的独立指标审计、报告生成。"""
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from scripts.research.research_draw_pattern_changes import LABELS,matches
from scripts.research.research_incumbent_residual import save


def description(rule):
    text=[]
    for j,bucket,edges in rule["conditions"]:
        lower=edges[bucket-1] if bucket else None
        upper=edges[bucket] if bucket<len(edges) else None
        interval=(f"< {upper:.4f}" if lower is None else
                  f"≥ {lower:.4f}" if upper is None else f"[{lower:.4f}, {upper:.4f})")
        text.append(LABELS[j]+" "+interval)
    return "；".join(text)


def execute(work):
    patterns=work/"draw_pattern_changes_2026-11-01"
    head=work/"draw_pattern_head_final_2026-11-01"
    discovery=json.loads((patterns/"discovery.json").read_text())
    raw=json.loads((work/"change_direction_round139_2026-11-01/features.json").read_text())
    market=json.loads((work/"change_direction_round39_2026-10-31/features.json").read_text())
    mi={r["id"]:r for r in market}
    fi={r["id"]:{**r,"market_features":mi[r["id"]]["market_features"]} for r in raw}
    hashes,metrics={},{}
    checks={"scalar_metric_groups":0,"prior_identities":0,"target_appearances":0}
    for folder in (patterns,head):
        assert json.loads((folder/"verification.json").read_text())["status"]=="PASS"
        rows=json.loads((folder/"predictions.json").read_text())
        summary=json.loads((folder/"summary.json").read_text())
        assert len(rows)==len({r["id"] for r in rows})==258
        seen=[]
        for fold in json.loads((folder/"folds.json").read_text()):
            for rid in fold["training_ids"]:
                assert fi[rid]["league"]==fold["league"] and fi[rid]["date"]<fold["date"]
                checks["prior_identities"]+=1
            seen.extend(fold["target_ids"])
        assert len(seen)==len(set(seen))==258
        checks["target_appearances"]+=len(seen)
        for arm,s in summary["overall"].items():
            matrix=[[0]*3 for _ in range(3)]
            losses,briers=[],[]
            gained,lost=[],[]
            for r in rows:
                p,y=r["arms"][arm],r["label"]
                top=max(range(3),key=lambda k:p[k])
                base=max(range(3),key=lambda k:r["arms"]["round94_best"][k])
                matrix[y][top]+=1
                losses.append(-math.log(p[y]))
                briers.append(math.fsum((p[k]-int(k==y))**2 for k in range(3)))
                if top==y and base!=y:
                    gained.append(r["id"])
                if top!=y and base==y:
                    lost.append(r["id"])
            assert matrix==s["confusion"]
            assert sum(matrix[k][k] for k in range(3))==s["hits"]
            assert abs(math.fsum(losses)/258-s["nll"])<1e-12
            assert abs(math.fsum(briers)/258-s["brier"])<1e-12
            assert summary["changes"][arm]=={"gained_ids":gained,"lost_ids":lost}
            checks["scalar_metric_groups"]+=1
        for p,digest in json.loads((folder/"source_hashes.json").read_text()).items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==digest
        for p in folder.glob("*.json"):
            hashes[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
        metrics[folder.name]=summary
    pattern_stats=metrics[patterns.name]["pattern_target_statistics"]
    h=metrics[head.name]
    arm="draw_head_ridge3.0_blend0.5"
    assert h["overall"][arm]["hits"]==155
    league_names={"la_liga":"西甲","serie_a":"意甲","premier_league":"英超",
                  "ligue_1":"法甲","bundesliga":"德甲"}
    lines=[
        "# 容易出现平局的数据变化与定向优化（2026-11-01）","",
        "## 结果与风险","",
        "独立平局分支的固定候选达到155/258（60.08%），对照为153/258（59.30%），"
        "净增2场、无原有命中丢失。平局命中8→10，召回率12.70%→15.87%，误报3→4，"
        "平局精确率72.73%→71.43%。NLL 0.963128→0.958637，Brier 0.571365→0.568900。"
        "该结果是已多轮观察队列上的研究增益，并非线上冻结验收。新增误报及部分联赛概率"
        "质量退步，尚未满足当前平局改善的全部发布要求，不激活生产。","",
        "## 哪些数据组合更容易出平局","",
        "下表每个阈值均由上一季同联赛前60%日期的三分位数产生，先在该段发现，"
        "再要求上一季后40%日期验证段的平局率高于其联赛基线且高于平均盘口平局概率。"
        "本季比例仅用于描述复查，不用于规则筛选。数据为真实三盘与目标日前历史特征。","",
        "| 联赛 | 数据组合 | 旧季发现段 | 旧季验证段 | 本季观察 | 判断 |",
        "|---|---|---:|---:|---:|---|",
    ]
    focus={
        "la_liga":["market_draw_bin1"],
        "premier_league":["pace_change_bin1","balance_gap_change_bin1","joint_defense_change_bin2"],
        "ligue_1":["recent_goals_gap_bin0","recent_goals_total_bin1","joint_defense_change_bin2"],
        "bundesliga":["joint_defense_change_bin2","joint_attack_change_bin2"],
        "serie_a":["joint_npxga_change_bin1"],
    }
    for league,names in focus.items():
        for name in names:
            r=next(r for r in pattern_stats[league] if r["name"]==name)
            a,b,c=r["early"],r["validation"],r["current_descriptive"]
            assessment=("本季方向一致，样本仍少" if c["draw_rate"] is not None and
                        c["draw_rate"]>c["mean_market_draw"] else "本季未延续，应收缩")
            counts=[f"{q['draws']}/{q['n']}（{q['draw_rate']:.1%}）" for q in (a,b,c)]
            lines.append(f"| {league_names[league]} | {description(r)} | "
                         f"{counts[0]} | {counts[1]} | {counts[2]} | {assessment} |")
    lines += [
        "","西甲中等偏高的盘口平局概率组最突出：本季9/16，约56.3%，"
        "平均盘口平局概率约28.7%。该组旧季发现18/47、验证11/35，属于值得优先研究"
        "的信号，但16场不能证明未来仍有56%的平局概率。","",
        "英超的信号集中在近期预计总进球变化不大、强弱差变化处于中段，以及防守失球"
        "预期上升。法甲则更关注近期主客预计进球差较小、预计总进球处于中段和防守"
        "变化。防守变差不必然指向小球平局，因此不能把所有平局压成低节奏0:0/1:1。","",
        "德甲的旧季信号发生明显季间变化：双方防守变化较高组从旧季约30%–33%平局"
        "降到本季2/18；进攻变化较高组本季仅3/20。意甲已通过旧季分段要求的变化规则"
        "在本季也未明显延续。不能跨联赛统一上调，且不能只选本季看起来高的桶。","",
        "## 针对变化的优化方法","",
        "第一步固定全部旧季分段合格规则，不依据本季标签选规则；每个规则转为"
        "独立平局模型的0/1特征。每个目标北京日仅用同联赛严格更早场次训练，"
        "旧季权重0.25、本季1。模型预测平局相对真实盘口平局概率的残差，"
        "不把旧季盘口当作round94完整链历史OOF。","",
        "第二步以固定50%比例融合新的平局分支和原完整链平局概率；"
        "主客条件概率比例保持原样。原模型已选平的场次原概率直接保留，"
        "保护已有平局命中。固定L2=3，截距L2=12，logit修正限幅0.7。"
        "强收缩L2=12与100%新分支分别作为完整对照，不事后拼接联赛赢家。","",
        "| 方案 | 命中/258 | 平局命中/误报 | 新增/丢失 | NLL | Brier |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name,s in h["overall"].items():
        c=h["changes"][name]
        lines.append(f"| {name} | {s['hits']} | {s['draw_hits']}/{s['draw_false_alarms']} | "
                     f"{len(c['gained_ids'])}/{len(c['lost_ids'])} | {s['nll']:.6f} | {s['brier']:.6f} |")
    lines += ["","全部新增长期命中来自法甲：洛里昂–图卢兹（31972）、昂热–洛里昂（32003）。"
              "第二场平局概率仅34.392%、主胜34.317%，优势约0.075个百分点，属于极薄边界，"
              "尤其需要新比赛验证。并不能按这两场表现选择法甲专用赢家。","",
              "西甲新增一场平局误报，但该场原主客方向也错，因此本批没有减少总命中。"
              "全体旧11场选平概率都受到保护；该保护与新队列中的表现需要继续评估。","",
              "三联赛NLL/Brier双项改善的条件本轮未满足：候选在西甲、法甲双项改善，"
              "德甲Brier退步、英超NLL微升、意甲双项退步。应保留155场研究候选，"
              "用新的未观察赛前冻结数据继续验收，而不是直接上线。","",
              "## 验证与来源","",
              "两条链均完整重拟合；逐折检查时间与联赛身份，独立标量概率与数值梯度通过，"
              "目标赛果污染不影响预测。独立报告审计再复算混淆矩阵、NLL/Brier、逐场得失。"
              "未用盘口缺失样本补分母，未伪造过去采集时间。","",
              "[完整数据组合和逐联赛统计](computer:///Users/bytedance/trae_projects/draw_pattern_changes_2026-11-01/summary.json)","",
              "[旧季发现及验证规则](computer:///Users/bytedance/trae_projects/draw_pattern_changes_2026-11-01/discovery.json)","",
              "[155场候选逐场预测](computer:///Users/bytedance/trae_projects/draw_pattern_head_final_2026-11-01/predictions.json)","",
              "[候选逐折训练身份与参数](computer:///Users/bytedance/trae_projects/draw_pattern_head_final_2026-11-01/folds.json)","",
              "[统一独立审计](computer:///Users/bytedance/trae_projects/draw_pattern_optimization_audit_2026-11-01.json)",""]
    (work/"draw_pattern_optimization_2026-11-01.md").write_text("\n".join(lines))
    save(work/"draw_pattern_optimization_audit_2026-11-01.json",
         {"status":"PASS",**checks,"source_hashes":hashes,
          "best_research_arm":arm,"production_activation":False})
    print(json.dumps(checks))


if __name__=="__main__":
    execute(ROOT.parent)
