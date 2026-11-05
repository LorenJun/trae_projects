"""平局比分类型、跨季组合与平局头边界的可复核研究；不修改生产。"""
import argparse
from collections import Counter
import hashlib
from itertools import combinations
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research.research_draw_pattern_changes import NAMES, vector, matches
from scripts.research.research_draw_pattern_report import description

BASE = "round94_best"
ARM = "draw_head_ridge3.0_blend0.5"
LEAGUES = {"la_liga": "西甲", "premier_league": "英超", "ligue_1": "法甲",
           "bundesliga": "德甲", "serie_a": "意甲"}
POLICY = {
    "purpose": "descriptive_subtype_and_cross_season_research_no_new_model",
    "score_types": ["0:0", "1:1", "2:2+"],
    "predictor_inputs": "market_features_and_strictly_prior_change_features_only",
    "postmatch_fields": "goals_label_used_only_for_descriptive_outcome_statistics",
    "combinations": "all_pairs_of_preexisting_2025_early_late_eligible_rules",
    "pair_support": [15, 10],
    "pair_qualification": "above_segment_base_and_market_mean_in_both_old_segments",
    "current_season": "descriptive_only_never_used_for_threshold_selection",
    "movement_patterns": "fixed_sign_rules_missing_initial_markets_excluded",
    "missing_values": "excluded_never_imputed_zero",
    "confidence": "Wilson_95_percent_descriptive_not_multiple_testing_corrected",
    "production_activation": False, "untouched_holdout": False,
}


def subtype(r):
    if r["label"] != 1:
        return "non_draw"
    g = r["goals"]
    assert g[0] == g[1]
    return "0:0" if g[0] == 0 else "1:1" if g[0] == 1 else "2:2+"


def wilson(k, n):
    if not n:
        return None
    z = 1.959963984540054
    p, den = k / n, 1 + z*z/n
    middle = (p + z*z/(2*n)) / den
    width = z * math.sqrt(p*(1-p)/n + z*z/(4*n*n)) / den
    return [middle-width, middle+width]


def summarize(rows):
    n = len(rows)
    counts = Counter(subtype(r) for r in rows)
    draws = n-counts["non_draw"]
    return {"n": n, "draws": draws, "draw_rate": draws/n if n else None,
            "draw_rate_ci95": wilson(draws, n),
            "mean_market_draw": math.fsum(r["arms"]["market"][1] for r in rows)/n if n else None,
            "score_types": {s: counts[s] for s in POLICY["score_types"]},
            "non_draw_home": sum(r["label"] == 0 for r in rows),
            "non_draw_away": sum(r["label"] == 2 for r in rows),
            "ids": [r["id"] for r in rows]}


def medians(rows):
    result = {}
    for j, name in enumerate(NAMES):
        values = sorted(vector(r)[j] for r in rows if math.isfinite(vector(r)[j]))
        n = len(values)
        median = ((values[(n-1)//2] + values[n//2])/2) if n else None
        result[name] = {"n": n, "missing": len(rows)-n, "median": median}
    return result


def above(s, base):
    return bool(s["n"] and s["draw_rate"] > max(base["draw_rate"], s["mean_market_draw"]))


def movement(r, name):
    m = r["market_features"]
    fields = {"draw_up_ou_down": [4, 9], "draw_up_ou_up": [4, 9],
              "draw_up_ou_flat": [4, 9], "euro_asian_aligned": [0, 2, 3, 5, 6, 7],
              "euro_asian_diverged": [0, 2, 3, 5, 6, 7]}[name]
    if not all(math.isfinite(m[k]) for k in fields):
        return None
    if name.startswith("draw_up"):
        return m[4] > 1e-12 and (
            m[9] < -1e-12 if name.endswith("down") else
            m[9] > 1e-12 if name.endswith("up") else abs(m[9]) <= 1e-12)
    # 基于终盘热门方的欧赔概率变化和亚盘绝对深度变化；不含水位。
    favorite = 0 if m[0] >= m[2] else 2
    euro = m[3+favorite]
    asian = abs(m[6])-abs(m[6]-m[7])
    product = euro*asian
    return product > 1e-12 if name.endswith("aligned") else product < -1e-12


def pct(s):
    return f'{s["draws"]}/{s["n"]}（{s["draw_rate"]:.1%}）' if s["n"] else "无样本"


def ranking(rows, fi, score_type):
    positive = [r for r in rows if subtype(fi[r["id"]]) == score_type]
    negative = [r for r in rows if r["label"] != 1]
    scores = {}
    for arm in (BASE, ARM, "market"):
        def probability(r):
            return fi[r["id"]]["arms"]["market"][1] if arm == "market" else r["arms"][arm][1]
        n = len(positive)*len(negative)
        wins = math.fsum(1. if probability(a)>probability(b) else
                         .5 if probability(a)==probability(b) else 0.
                         for a in positive for b in negative)
        scores[arm] = wins/n if n else None
    return {"positive": len(positive), "non_draw_negative": len(negative),
            "other_draw_types_excluded": True, "auc": scores}


def execute(work, verify):
    out = work / "draw_subtype_features_2026-11-01"
    head = work / "draw_pattern_head_final_2026-11-01"
    patterns = work / "draw_pattern_changes_2026-11-01"
    paths = [work/"change_direction_round139_2026-11-01/features.json",
             work/"change_direction_round39_2026-10-31/features.json",
             head/"predictions.json", head/"folds.json", patterns/"discovery.json",
             head/"verification.json", Path(__file__),
             ROOT/"scripts/research/research_draw_pattern_changes.py",
             ROOT/"scripts/research/research_draw_pattern_report.py"]
    raw, market, predictions, folds, discovery = [json.loads(p.read_text()) for p in paths[:5]]
    assert json.loads(paths[5].read_text())["status"] == "PASS"
    for folder in (head, patterns):
        for p, digest in json.loads((folder/"source_hashes.json").read_text()).items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    mi = {r["id"]: r for r in market}
    data = []
    for r in raw:
        m = mi[r["id"]]
        assert all(r[k] == m[k] for k in ("id", "date", "league", "season", "label", "goals"))
        assert all(math.isfinite(m["market_features"][k]) for k in [0, 1, 2])
        assert r["label"] == (1 if r["goals"][0] == r["goals"][1] else
                              0 if r["goals"][0] > r["goals"][1] else 2)
        data.append({**r, "market_features": m["market_features"]})
    fi = {r["id"]: r for r in data}
    targets = [fi[r["id"]] for r in predictions]
    assert len(targets) == len({r["id"] for r in targets}) == 258
    feature_missing = {
        "all_rows": [r["id"] for r in data if not all(
            math.isfinite(r["market_features"][k]) for k in [0, 1, 2, 6, 8])],
        "target_rows": [r["id"] for r in targets if not all(
            math.isfinite(r["market_features"][k]) for k in [0, 1, 2, 6, 8])],
        "meaning": "missing_transformed_market_field_not_proof_raw_market_absent",
    }
    groups, rule_groups, pairs, movements = {}, {}, {}, {}
    for league, d in discovery.items():
        early = [fi[rid] for rid in d["early_ids"]]
        late = [fi[rid] for rid in d["validation_ids"]]
        current = [r for r in targets if r["league"] == league]
        segments = {"early": early, "validation": late, "current": current}
        groups[league] = {}
        for segment, rows in segments.items():
            groups[league][segment] = {
                "summary": summarize(rows),
                "feature_profiles": {s: medians([r for r in rows if subtype(r) == s])
                                     for s in ["non_draw", *POLICY["score_types"]]},
            }
        eligible = [r for r in d["rules"] if r["eligible"]]
        rule_groups[league] = []
        for rule in eligible:
            rule_groups[league].append({
                "name": rule["name"], "description": description(rule),
                **{s: summarize([r for r in rows if matches(r, rule)])
                   for s, rows in segments.items()}})
        pairs[league] = []
        for a, b in combinations(eligible, 2):
            if a["conditions"][0][0] == b["conditions"][0][0]:
                continue
            stats = {s: summarize([r for r in rows if matches(r, a) and matches(r, b)])
                     for s, rows in segments.items()}
            qualifies = stats["early"]["n"] >= 15 and stats["validation"]["n"] >= 10
            qualifies = qualifies and all(above(stats[s], summarize(segments[s]))
                                          for s in ("early", "validation"))
            pairs[league].append({"names": [a["name"], b["name"]],
                                  "description": description(a)+"；"+description(b),
                                  "old_qualified": qualifies, **stats})
        movements[league] = {}
        for name in ["draw_up_ou_down", "draw_up_ou_up", "draw_up_ou_flat",
                     "euro_asian_aligned", "euro_asian_diverged"]:
            movements[league][name] = {}
            for segment, rows in segments.items():
                matched = [r for r in rows if movement(r, name) is True]
                missing = [r["id"] for r in rows if movement(r, name) is None]
                movements[league][name][segment] = {
                    **summarize(matched), "missing": len(missing), "missing_ids": missing,
                    "available": len(rows)-len(missing)}
    recall = {}
    for s in POLICY["score_types"]:
        rows = [r for r in predictions if subtype(fi[r["id"]]) == s]
        recall[s] = {"n": len(rows), **{
            arm: sum(max(range(3), key=lambda k: r["arms"][arm][k]) == 1 for r in rows)
            for arm in (BASE, ARM)}}
    subtype_ranking = {
        league: {s: ranking(predictions if league == "overall" else
                            [r for r in predictions if r["league"] == league], fi, s)
                 for s in POLICY["score_types"]}
        for league in ["overall", *LEAGUES]}
    foldi = {(f["league"], f["date"]): f for f in folds}
    case_details, prior_checks, scalar_checks = [], 0, 0
    for fold in folds:
        assert set(fold["training_ids"]).isdisjoint(fold["target_ids"])
        for rid in fold["training_ids"]:
            assert fi[rid]["league"] == fold["league"] and fi[rid]["date"] < fold["date"]
            prior_checks += 1
    for p in predictions:
        r = fi[p["id"]]
        b, c = p["arms"][BASE], p["arms"][ARM]
        topb = max(range(3), key=lambda k: b[k])
        topc = max(range(3), key=lambda k: c[k])
        if topc != 1:
            continue
        fold = foldi[(r["league"], r["date"])]
        rules = [q for q in discovery[r["league"]]["rules"] if q["eligible"]]
        beta = fold["models"]["3.0"]["beta"]
        assert [q["name"] for q in rules] == fold["rule_names"]
        terms = [{"name": q["name"], "description": description(q),
                  "coefficient": beta[j+1],
                  "contribution": beta[j+1] if matches(r, q) else 0.,
                  "triggered": matches(r, q)} for j, q in enumerate(rules)]
        delta = max(-.7, min(.7, beta[0]+math.fsum(t["contribution"] for t in terms)))
        m = r["arms"]["market"][1]
        odds = m/(1-m)*math.exp(delta)
        pd = .5*b[1]+.5*odds/(1+odds)
        recomputed = b if topb == 1 else [(1-pd)*b[0]/(b[0]+b[2]), pd,
                                         (1-pd)*b[2]/(b[0]+b[2])]
        assert max(abs(a-v) for a, v in zip(c, recomputed)) < 1e-12
        scalar_checks += 1
        thresholds = {a: p["arms"][a][1]-max(p["arms"][a][0], p["arms"][a][2])
                      for a in p["arms"]}
        case_details.append({
            "id": r["id"], "league": r["league"], "date": r["date"],
            "home": r["home"], "away": r["away"], "goals": r["goals"],
            "new_draw_pick": topb != 1, "correct": r["label"] == 1,
            "protected_baseline": topb == 1, "baseline": b, "candidate": c,
            "top1_draw_margins": thresholds,
            "required_draw_probability_given_home_away_ratio":
                max(b[0], b[2])/(b[0]+b[2]+max(b[0], b[2])),
            "market_draw": m, "intercept": beta[0], "delta": delta, "terms": terms,
            "features": {name: value if math.isfinite(value) else None
                         for name, value in zip(NAMES, vector(r))}})
    result = {"policy": POLICY, "overall_current": summarize(targets),
              "market_feature_coverage": feature_missing,
              "complete_market_feature_current": summarize(
                  [r for r in targets if r["id"] not in feature_missing["target_rows"]]),
              "recall_by_subtype": recall, "league_segments": groups,
              "draw_score_ranking_by_subtype": subtype_ranking,
              "eligible_rule_statistics": rule_groups, "pair_statistics": pairs,
              "movement_statistics": movements, "candidate_draw_cases": case_details,
              "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
              "checks": {"identity_rows": len(data), "prior_identities": prior_checks,
                         "candidate_scalar_checks": scalar_checks}}
    lines = ["# 平局特征继续分析（2026-11-01）", "",
             "258场为此前反复观察的研究队列，实际63平（24.42%）；当前分析不构成新的冻结验收。",
             "使用现有市场特征与赛前历史变化作解释变量。目标比分仅用于事后类型标签；"
             "初盘缺失不补零。盘口方向分析只含欧赔概率与亚盘深度，不含水位，"
             "不能据此认定低水诱导或高水造热。", "",
             f'发现原研究矩阵有{len(feature_missing["all_rows"])}行终盘亚盘特征缺失，'
             f'其中当前258场有{len(feature_missing["target_rows"])}场：'
             + "、".join(feature_missing["target_rows"])+"。这不证明原始盘口不存在，"
             "但该矩阵不能冒称全258场三盘字段完整；涉及亚盘的规则排除缺失，"
             "其他字段描述保留并单列分母。当前完整终盘字段子集为256场，"
             "原155/258仅沿用研究候选统计，不作完整三盘资格发布。", "",
             "## 平局类型与漏判", "",
             "| 类型 | 真实场数 | 占平局 | 基准命中 | 候选命中 |",
             "|---|---:|---:|---:|---:|"]
    for s, v in recall.items():
        lines.append(f'| {s} | {v["n"]} | {v["n"]/63:.1%} | {v[BASE]} | {v[ARM]} |')
    lines += ["", "1:1漏判24场，占全部53场漏判的45.3%，是本轮最明确的改善缺口。"
              "候选的新增命中落在0:0与2:2，尚未改善1:1。", "",
              "## 概率排序能否区分平局类型", "",
              "AUC以每种真实平局为正例、195场非平为负例；其他平局类型不当作负例。"
              "这里评估的是总平局概率的分型区分能力，未训练分型概率。"
              "全联赛汇总受联赛构成影响，独立联赛结果与分母保留在JSON。", "",
              "| 类型 | 基准平局概率AUC | 候选AUC | 市场AUC |",
              "|---|---:|---:|---:|"]
    for s, v in subtype_ranking["overall"].items():
        lines.append(f'| {s} | {v["auc"][BASE]:.4f} | {v["auc"][ARM]:.4f} | '
                     f'{v["auc"]["market"]:.4f} |')
    lines += ["", "## 联赛独立的类型分布", "",
              "| 联赛 | 场数 | 实际平局 | 0:0 | 1:1 | 2:2以上 |",
              "|---|---:|---:|---:|---:|---:|"]
    for league, g in groups.items():
        s = g["current"]["summary"]
        lines.append(f'| {LEAGUES[league]} | {s["n"]} | {pct(s)} | '
                     + " | ".join(str(s["score_types"][t]) for t in POLICY["score_types"])+" |")
    lines += ["", "## 赛前特征的比分类型画像", "",
              "下面是本季各类型的中位数，仅为描述，不能按本季标签反向生成筛选阈值。"
              "完整联赛独立画像与缺失分母见JSON。", "",
              "| 类型 | 样本 | 大小球线 | 欧赔主客概率差 | 近期预计总进球 | 近期预计进球差 | 防守失球预期变化合计 |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for s in ["non_draw", *POLICY["score_types"]]:
        rows = [r for r in targets if subtype(r) == s]
        v = medians(rows)
        names = ["totals_line", "market_balance_gap", "recent_goals_total",
                 "recent_goals_gap", "joint_defense_change"]
        lines.append(f'| {s} | {len(rows)} | '+ " | ".join(
            f'{v[n]["median"]:.4f}' if v[n]["median"] is not None else "缺失" for n in names)+" |")
    lines += ["", "## 旧季验证过的组合及季间反转", "",
              "组合为既有旧季合格单规则的全部两两交集；旧季发现/验证支持度至少15/10，"
              "且两段平局率均超过该段基线和平均市场概率。"
              "这些组合共享既有发现数据，仍有多重比较风险，不能视作独立确认。"
              "本季结果只观察，不用于组合资格或排序。正文每联赛列旧季最强3组，"
              "按两段相对市场概率的最小超额排序；所有114组合保留在JSON。", "",
              "| 联赛 | 组合 | 旧季发现 | 旧季验证 | 本季 | 负例主/客胜 |",
              "|---|---|---:|---:|---:|---:|"]
    for league, ps in pairs.items():
        qualified = [p for p in ps if p["old_qualified"]]
        qualified.sort(key=lambda p: -min(p[s]["draw_rate"]-p[s]["mean_market_draw"]
                                         for s in ("early", "validation")))
        for p in qualified[:3]:
            s = p["current"]
            lines.append(f'| {LEAGUES[league]} | {p["description"]} | {pct(p["early"])} | '
                         f'{pct(p["validation"])} | {pct(s)} | '
                         f'{s["non_draw_home"]}/{s["non_draw_away"]} |')
        if not qualified:
            lines.append(f'| {LEAGUES[league]} | 无满足支持度的组合 | — | — | — | — |')
    lines += ["", "## 固定变盘组合", "",
              "上涨/下跌使用真实初终差的符号，不按标签选幅度。欧亚同向/背离针对"
              "终盘热门方的欧赔概率变化与亚盘绝对深度变化；平盘不计同向或背离。", "",
              "| 联赛 | 信号 | 旧季发现 | 旧季验证 | 本季 | 本季可读/缺初盘 |",
              "|---|---|---:|---:|---:|---:|"]
    labels = {"draw_up_ou_down": "平局概率升+大小球降", "draw_up_ou_up": "平局概率升+大小球升",
              "draw_up_ou_flat": "平局概率升+大小球不变",
              "euro_asian_aligned": "欧亚方向同向", "euro_asian_diverged": "欧亚方向背离"}
    for league, ms in movements.items():
        for name, seg in ms.items():
            c = seg["current"]
            lines.append(f'| {LEAGUES[league]} | {labels[name]} | {pct(seg["early"])} | '
                         f'{pct(seg["validation"])} | {pct(c)} | {c["available"]}/{c["missing"]} |')
    lines += ["", "## 新增命中与全部误报", "",
              "系数贡献是同一相关特征模型的条件解释，不是因果效应。"
              "加强正则后是否仍选平用既有ridge12/50%候选复查；不重训、不按结果调阈值。", "",
              "| 比赛 | 实际 | 基准平概率→候选 | 平局领先第二名 | 强正则仍选平 | 类型 |",
              "|---|---|---:|---:|---|---|"]
    for c in case_details:
        if c["correct"] and not c["new_draw_pick"]:
            continue
        margin = c["top1_draw_margins"]["draw_head_ridge12.0_blend0.5"]
        kind = "新增命中" if c["correct"] else "新增误报" if c["new_draw_pick"] else "原有误报（保护）"
        lines.append(f'| {c["id"]} {c["home"]}–{c["away"]} | '
                     f'{c["goals"][0]}:{c["goals"][1]} | {c["baseline"][1]:.2%}→'
                     f'{c["candidate"][1]:.2%} | {c["top1_draw_margins"][ARM]*100:.4f}百分点 | '
                     f'{"是" if margin>=0 else "否"} | {kind} |')
    lines += ["", "各新增选平场次的实际贡献：", ""]
    for c in case_details:
        if c["new_draw_pick"]:
            terms = sorted([t for t in c["terms"] if t["triggered"]],
                           key=lambda t: -abs(t["contribution"]))
            lines.append(f'- {c["id"]}：截距{c["intercept"]:+.4f}；'
                         + "；".join(f'{t["description"]}：{t["contribution"]:+.4f}' for t in terms)
                         + f'；截断后logit修正{c["delta"]:+.4f}。')
    lines += ["", "## 研究边界与可重复核验", "",
              "当前优先结论：1:1的样本最多但命中最少，应先改善这类比赛的平局排序。"
              "在本批描述性分型排序中，1:1的AUC从基准0.6213降至候选0.5552，"
              "市场为0.7004；0:0则从0.6348升至0.6850。总命中提高掩盖了1:1排序退步，"
              "应把分型排序和概率质量纳入后续研究对照，不能仅追求多选平。"
              "平局共同出现较小欧赔主客概率差，但0:0的近期模型进球差并不更小，"
              "因此不能把模型强弱接近当成所有平局的必要条件。"
              "2:2以上的大小球中位线为3.0，也不能被小球筛选排除。", "",
              "英超平局概率升且大小球降的平局率为旧季15/34、5/12，本季2/5；"
              "法甲同信号为8/30、4/10、本季0/5。英超可继续观察，5场支持度不足以定规则；"
              "法甲不能照搬。德甲双方进攻变化高且非点球失球xG变化高组合，"
              "旧季6/15、7/17，本季仅1/8，出现反转。", "",
              "法甲新增两场命中均触发近期预计进球差低、近期预计总进球中段、"
              "防守失球预期变化高的既有规则，但加强正则后两场均不再Top1选平；"
              "新增西甲3:1误报却仍选平。收缩强度无法单独消除该误报并保留两场增益。", "",
              "155/258候选沿用前一轮，不把本轮画像、组合或比分分型写入模型。"
              "下一步优化应先比较三类平局的独立前序概率排序，并约束误报与主客方向损失；"
              "最终以未观察的未来赛前冻结队列检验。只按小球或整体升平无法覆盖高比分平局。",
              f'身份核对{len(data)}行、严格前日训练关系{prior_checks}项、'
              f'实际选平概率独立标量复算{scalar_checks}场。JSON保留全部组合、负例ID、'
              "缺失分母、系数与输入散列。验证模式重新计算并对比完整JSON及报告。", ""]
    report = "\n".join(lines)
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
        **result["checks"], "candidate_unchanged": True}, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps({"output": str(out), "subtypes": recall,
                      "qualified_pairs": {l: sum(p["old_qualified"] for p in ps)
                                          for l, ps in pairs.items()},
                      "verification": verify}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    execute(args.work.resolve(), args.verify)
