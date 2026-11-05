"""1:1跨季特征、相近比分负例及既有平局头压低原因研究。"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research.research_draw_pattern_changes import NAMES, vector, matches
from scripts.research.research_draw_pattern_report import description
from scripts.research.research_draw_subtype_features import LEAGUES, BASE, ARM, wilson

POLICY = {
    "focus": "one_one_vs_non_draw_and_adjacent_one_goal_results",
    "rules": "all_preexisting_old_early_tertile_bins_not_current_selected",
    "eligibility": "old_early_n15_late_n10_one_one_at_least3_each_rate_above_segment_base",
    "ranking": "minimum_old_segment_one_one_lift_then_rule_order",
    "feature_direction": "early_old_one_one_vs_non_draw_auc_only",
    "current_labels": "descriptive_only_no_selection_or_probability_change",
    "poisson": "safe_prior_lambdas48_49_and52_53_independent_1_1_mass_diagnostic",
    "missing": "excluded_and_counted_never_zero_filled",
    "cohort": "previously_inspected_258_research_rows_not_frozen_acceptance",
    "production_activation": False,
}


def one(r):
    return r["goals"] == [1, 1]


def summary(rows):
    n = len(rows)
    k = sum(one(r) for r in rows)
    counts = Counter(f'{r["goals"][0]}:{r["goals"][1]}' for r in rows)
    return {"n": n, "one_one": k, "rate": k/n if n else None,
            "ci95": wilson(k, n), "all_draws": sum(r["label"] == 1 for r in rows),
            "near_non_draw": sum(r["goals"] in ([1, 0], [0, 1], [2, 1], [1, 2]) for r in rows),
            "home_wins": sum(r["label"] == 0 for r in rows),
            "away_wins": sum(r["label"] == 2 for r in rows),
            "scores": dict(counts), "ids": [r["id"] for r in rows]}


def auc(positive, negative):
    if not positive or not negative:
        return None
    return math.fsum(1. if a>b else .5 if a==b else 0. for a in positive for b in negative)/(
        len(positive)*len(negative))


def feature(r, j):
    if j < len(NAMES):
        return vector(r)[j]
    x = r["change_features"]
    h, a = (x[48], x[49]) if j == len(NAMES) else (x[52], x[53])
    assert h >= 0 and a >= 0
    return h*a*math.exp(-h-a)


def metric(rows, j, direction):
    good = [r for r in rows if math.isfinite(feature(r, j))]
    p = [direction*feature(r, j) for r in good if one(r)]
    neg = [direction*feature(r, j) for r in good if r["label"] != 1]
    near = [direction*feature(r, j) for r in good
            if r["goals"] in ([1, 0], [0, 1], [2, 1], [1, 2])]
    return {"one_one_n": len(p), "non_draw_n": len(neg), "near_n": len(near),
            "missing": len(rows)-len(good), "auc": auc(p, neg), "near_auc": auc(p, near)}


def text(s):
    return f'{s["one_one"]}/{s["n"]}（{s["rate"]:.1%}）' if s["n"] else "无样本"


def execute(work, verify):
    source = work/"draw_subtype_features_2026-11-01/evidence.json"
    paths = [work/"change_direction_round139_2026-11-01/features.json",
             work/"change_direction_round39_2026-10-31/features.json",
             work/"draw_pattern_changes_2026-11-01/discovery.json",
             work/"draw_pattern_head_final_2026-11-01/predictions.json",
             work/"draw_pattern_head_final_2026-11-01/folds.json", source, Path(__file__),
             ROOT/"scripts/research/research_draw_pattern_changes.py",
             ROOT/"scripts/research/research_draw_subtype_features.py"]
    raw, market, discovery, predictions, folds, previous = [
        json.loads(p.read_text()) for p in paths[:6]]
    assert json.loads((source.parent/"verification.json").read_text())["status"] == "PASS"
    for p, digest in previous["source_hashes"].items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    mi = {r["id"]: r for r in market}
    fi = {}
    for r in raw:
        m = mi[r["id"]]
        assert all(r[k] == m[k] for k in ("id", "date", "league", "goals", "label", "season"))
        fi[r["id"]] = {**r, "market_features": m["market_features"]}
    assert len(predictions) == len({r["id"] for r in predictions}) == 258
    names = [*NAMES, "prior_poisson_1_1_mass", "recent_poisson_1_1_mass"]
    leagues, cases = {}, []
    foldi = {(f["league"], f["date"]): f for f in folds}
    for league, d in discovery.items():
        segments = {"early": [fi[rid] for rid in d["early_ids"]],
                    "validation": [fi[rid] for rid in d["validation_ids"]],
                    "current": [fi[p["id"]] for p in predictions if p["league"] == league]}
        assert max(r["date"] for r in segments["early"]) < min(
            r["date"] for r in segments["validation"])
        assert max(r["date"] for r in segments["validation"]) < min(
            r["date"] for r in segments["current"])
        profiles = []
        for j, name in enumerate(names):
            first = metric(segments["early"], j, 1)
            direction = 1 if first["auc"] is None or first["auc"] >= .5 else -1
            profiles.append({"name": name, "direction": direction,
                             **{s: metric(rows, j, direction) for s, rows in segments.items()}})
        baselines = {s: summary(rows) for s, rows in segments.items()}
        rules = []
        for order, q in enumerate(d["rules"]):
            stats = {s: summary([r for r in rows if matches(r, q)])
                     for s, rows in segments.items()}
            eligible = (stats["early"]["n"] >= 15 and stats["validation"]["n"] >= 10
                        and all(stats[s]["one_one"] >= 3 and
                                stats[s]["rate"] > baselines[s]["rate"]
                                for s in ["early", "validation"]))
            strength = min(stats[s]["rate"]-baselines[s]["rate"] for s in
                           ["early", "validation"]) if eligible else None
            rules.append({"name": q["name"], "description": description(q),
                          "old_draw_eligible": q["eligible"], "eligible": eligible,
                          "strength": strength, "order": order, **stats})
        ranked = sorted([q for q in rules if q["eligible"]],
                        key=lambda q: (-q["strength"], q["order"]))
        leagues[league] = {"baselines": baselines, "feature_auc": profiles,
                           "rules": rules, "top_old_rules": [q["name"] for q in ranked[:3]]}
    for p in predictions:
        r = fi[p["id"]]
        if not one(r):
            continue
        fold = foldi[(r["league"], r["date"])]
        rules = [q for q in discovery[r["league"]]["rules"] if q["eligible"]]
        beta = fold["models"]["3.0"]["beta"]
        contributions = [{"name": q["name"], "coefficient": beta[j+1],
                          "triggered": matches(r, q),
                          "contribution": beta[j+1] if matches(r, q) else 0.}
                         for j, q in enumerate(rules)]
        b, c = p["arms"][BASE], p["arms"][ARM]
        top = lambda a: max(range(3), key=lambda k: a[k])
        delta = max(-.7, min(.7, beta[0]+math.fsum(q["contribution"] for q in contributions)))
        m = r["arms"]["market"][1]
        odds = m/(1-m)*math.exp(delta)
        d = .5*b[1]+.5*odds/(1+odds)
        anchor_component = .5*(m-b[1])
        residual_component = .5*(odds/(1+odds)-m)
        expected = b if top(b) == 1 else [(1-d)*b[0]/(b[0]+b[2]), d,
                                         (1-d)*b[2]/(b[0]+b[2])]
        assert max(abs(a-z) for a, z in zip(expected, c)) < 1e-12
        assert top(b) == 1 or abs(
            c[1]-b[1]-anchor_component-residual_component) < 1e-12
        assert all(fi[rid]["date"] < r["date"] and fi[rid]["league"] == r["league"]
                   for rid in fold["training_ids"])
        cases.append({"id": r["id"], "league": r["league"], "home": r["home"],
                      "away": r["away"], "baseline": b, "candidate": c, "market_draw": m,
                      "draw_probability_change": c[1]-b[1], "base_correct": top(b) == 1,
                      "market_anchor_component": anchor_component,
                      "learned_residual_component": residual_component,
                      "components_applied": top(b) != 1,
                      "candidate_correct": top(c) == 1, "intercept": beta[0],
                      "raw_rule_sum": math.fsum(q["contribution"] for q in contributions),
                      "delta": delta, "terms": contributions,
                      "old_one_one_rules_triggered": [
                          q["name"] for q in discovery[r["league"]]["rules"]
                          if q["name"] in {z["name"] for z in leagues[r["league"]]["rules"]
                                           if z["eligible"]} and matches(r, q)],
                      "training_n": len(fold["training_ids"])})
    result = {"policy": POLICY, "leagues": leagues, "one_one_cases": cases,
              "summary": {"one_one": len(cases), "decreased": sum(
                  c["draw_probability_change"] < -1e-12 for c in cases),
                  "increased": sum(c["draw_probability_change"] > 1e-12 for c in cases),
                  "protected": sum(c["base_correct"] for c in cases)},
              "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}}
    lines = ["# 1:1平局特征与漏判原因（2026-11-01）", "",
             "本轮继续研究此前258场观察队列，不训练或激活新模型。"
             "目标比分只作为事后标签，解释变量来自赛前历史与现有盘口矩阵；"
             "缺失字段排除不补零。原矩阵2场缺亚盘特征，完整终盘字段子集256场。",
             "", "## 既有候选如何改变1:1概率", "",
             f'26场1:1中，候选压低{result["summary"]["decreased"]}场、抬高'
             f'{result["summary"]["increased"]}场，保护原有2场命中。'
             "整体命中仍2/26。分联赛观察如下：", "",
             "| 联赛 | 1:1场数 | 压低/抬高 | 基准AUC→候选AUC |",
             "|---|---:|---:|---:|"]
    for l in LEAGUES:
        cs = [c for c in cases if c["league"] == l]
        a = previous["draw_score_ranking_by_subtype"][l]["1:1"]["auc"]
        lines.append(f'| {LEAGUES[l]} | {len(cs)} | '
                     f'{sum(c["draw_probability_change"] < -1e-12 for c in cs)}/'
                     f'{sum(c["draw_probability_change"] > 1e-12 for c in cs)} | '
                     f'{a[BASE]:.4f}→{a[ARM]:.4f} |')
    lines += ["", "## 旧季两段均富集1:1的规则", "",
              "候选阈值沿用旧季发现段三分位数；每段至少15/10场且至少3场1:1，"
              "两段1:1比例均超过联赛同期基线。正文按旧季最小超额排序列前3项，"
              "本季不参与筛选。未作多重比较校正，仍属于后续研究线索。", "",
              "| 联赛 | 特征 | 旧季发现 | 旧季验证 | 本季1:1 | 本季相近非平负例 | 原平局头包含 |",
              "|---|---|---:|---:|---:|---:|---|"]
    for l, v in leagues.items():
        for name in v["top_old_rules"]:
            q = next(q for q in v["rules"] if q["name"] == name)
            lines.append(f'| {LEAGUES[l]} | {q["description"]} | {text(q["early"])} | '
                         f'{text(q["validation"])} | {text(q["current"])} | '
                         f'{q["current"]["near_non_draw"]} | '
                         f'{"是" if q["old_draw_eligible"] else "否"} |')
        if not v["top_old_rules"]:
            lines.append(f'| {LEAGUES[l]} | 无满足支持度的规则 | — | — | — | — | — |')
    lines += ["", "## 单特征排序与相近比分区分", "",
              "正例为1:1，负例为非平；相近负例仅1:0、0:1、2:1、1:2。"
              "正负方向仅由旧季发现段确定，正文列旧季验证AUC最高的3项（至少3正例、15负例）。"
              "本季是复查，不能由本季AUC反选特征；同样存在多重比较风险。", "",
              "| 联赛 | 特征及方向 | 发现AUC | 验证AUC | 本季AUC | 本季相近比分AUC |",
              "|---|---|---:|---:|---:|---:|"]
    for l, v in leagues.items():
        prof = [p for p in v["feature_auc"] if p["validation"]["one_one_n"] >= 3
                and p["validation"]["non_draw_n"] >= 15]
        prof.sort(key=lambda p: (-p["validation"]["auc"], names.index(p["name"])))
        for p in prof[:3]:
            c = p["current"]
            fmt = lambda x: f"{x:.4f}" if x is not None else "无样本"
            lines.append(f'| {LEAGUES[l]} | {p["name"]}（'
                         f'{"高" if p["direction"] > 0 else "低"}值） | '
                         f'{fmt(p["early"]["auc"])} | {fmt(p["validation"]["auc"])} | '
                         f'{fmt(c["auc"])} | {fmt(c["near_auc"])} |')
    lines += ["", "## 英超1:1逐场压低证据", "",
              "以下使用每场当时严格前日拟合的参数复算。"
              "总变化可精确拆为50%市场锚变化和50%新分支相对市场的残差。"
              "截距与规则系数是条件贡献，不能解释为因果。", "",
              "| 比赛 | 基准平概率→候选 | 市场平概率 | 市场锚贡献（百分点） | 学习残差贡献（百分点） | 触发规则 |",
              "|---|---:|---:|---:|---:|---|"]
    for c in cases:
        if c["league"] == "premier_league":
            lines.append(f'| {c["id"]} {c["home"]}–{c["away"]} | '
                         f'{c["baseline"][1]:.2%}→{c["candidate"][1]:.2%} | '
                         f'{c["market_draw"]:.2%} | {c["market_anchor_component"]*100:+.4f} | '
                         f'{c["learned_residual_component"]*100:+.4f} | '
                         + "、".join(q["name"] for q in c["terms"] if q["triggered"])+" |")
    lines += ["", "## 本轮最值得继续检验的特征", "",
              "西甲：中等预计进球差[0.2100,0.5241)在旧季1:1比例10/47、7/31，"
              "本季5/23；该规则未进入原总平局头。市场平局概率[27.05%,30.09%)"
              "则旧季11/47、8/35，本季4/16，已有分支纳入。"
              "这是比“双方越接近越必然平局”更具体的研究线索，仍有大量非1:1负例。", "",
              "英超：大小球降盘组旧季8/39、5/20，本季1/5；原总平局头未纳入。"
              "本季欧赔主客概率差中段2/13是另一个旧季可重复的线索，"
              "但当前5场1:1的支持度很小。不能仅按本季AUC选新模型。", "",
              "法甲：近期总进球中段旧季6/40、5/27，本季只有1/13，"
              "同组另外6场属于1:0、0:1、2:1、1:2相近负例。"
              "该特征帮到此前新增0:0/2:2，却不足以迁移为1:1增强依据。", "",
              "意甲与德甲：本季1:1仅5场、1场；多项旧季高AUC特征在本季反转，"
              "不支持直接加权。意甲5场1:1均被现有候选压低，需保留原方向对照。", "",
              "## 优化边界", "",
              "原分支按总平局规则筛选，可能漏掉只富集1:1的赛前特征；"
              "本轮明确登记这些未入选规则，并检查它们在相近非平赛果中的误报。"
              "Poisson的1:1质量只作安全赛前特征诊断，不能将其当成已训练分型模型。",
              "是否增强1:1分支必须另做逐日前序训练，同时比较全体胜平负NLL/Brier、"
              "1:1排序、平局误报与原主客命中损失。"
              "不按当前26场标签拼接联赛赢家，不把事后诊断冒称准确率提高。",
              "", "全部分桶、AUC分母、比分负例ID与26场逐场贡献保留于evidence.json。"
              "验证模式重新计算完整JSON和报告，并逐场复算既有候选概率及严格前日关系。", ""]
    report = "\n".join(lines)
    out = work/"draw_one_one_diagnosis_2026-11-01"
    if verify:
        assert result == json.loads((out/"evidence.json").read_text())
        assert report == (out/"report.md").read_text()
    else:
        assert out.parent.is_dir()
        if out.exists():
            assert out.is_dir() and {p.name for p in out.iterdir()} <= {
                "evidence.json", "report.md", "verification.json"}
        else:
            out.mkdir()
        (out/"evidence.json").write_text(json.dumps(result, ensure_ascii=False, indent=2,
                                                   allow_nan=False)+"\n")
        (out/"report.md").write_text(report)
    (out/"verification.json").write_text(json.dumps({
        "status": "PASS" if verify else "pending_repeat_verification",
        "scalar_probability_checks": len(cases), "candidate_unchanged": True}, indent=2)+"\n")
    print(json.dumps({"summary": result["summary"], "top_rules": {
        l: v["top_old_rules"] for l, v in leagues.items()}, "verify": verify}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    execute(args.work.resolve(), args.verify)
