"""带赛季衰减的同联赛滚动攻防与结果背离；继承独立复拟合和完整分母审计。"""
import argparse
import math
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research import research_league_data_increment as original

GROUPS = {
    "rolling_trend": {
        "direction": ["rolling_attack_change", "rolling_defense_change", "rolling_balance_change", "rolling_support"],
        "draw": ["rolling_total_change", "rolling_balance_abs_change", "rolling_low_score_change", "rolling_support"]},
    "finishing": {
        "direction": ["rolling_scoring_excess", "rolling_conceding_excess", "rolling_result_content_gap", "rolling_support"],
        "draw": ["rolling_total_excess", "rolling_excess_imbalance", "rolling_low_score", "rolling_support"]},
    "rolling_joint": {
        "direction": ["rolling_attack_change", "rolling_defense_change", "rolling_scoring_excess",
                      "rolling_conceding_excess", "rolling_venue_edge", "rolling_support"],
        "draw": ["rolling_total_change", "rolling_balance_abs_change", "rolling_low_score",
                 "rolling_total_excess", "rolling_support"]},
}
SPECS = {f"{family}_r{ridge}": {"family": family, "ridge": float(ridge)}
         for family in GROUPS for ridge in (1, 4)}
original_inputs = original.inputs
original_write_report = original.write_report


def inputs():
    rows, hashes = original_inputs()
    facts = original.routes.read(original.WORK/"fotmob_full_history_2026-11-02/facts.json")
    add_rolling(rows, facts)
    hashes[str(Path(__file__))] = original.routes.digest(__file__)
    return rows, hashes


def add_rolling(rows, facts, current_seasons=None):
    """同一配方用于历史核验与新目标；不得引入目标当日事实。"""
    seasons = {"fotmob:"+f["native_event_id"]: f["native_season"] for f in facts}
    seasons.update(current_seasons or {})
    indexed = {}
    for f in facts:
        f["_day"] = original.state.parse_time(f["kickoff"]).astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
        for own in ("home", "away"):
            other = "away" if own == "home" else "home"
            key = f["league"], f["teams"][own]["team_id"]
            indexed.setdefault(key, []).append({
                "id": "fotmob:"+f["native_event_id"], "date": f["_day"], "kickoff": f["kickoff"],
                "season": f["native_season"], "venue": own, "xf": f["xg"][own], "xa": f["xg"][other],
                "gf": f["score"][own], "ga": f["score"][other]})
    for queue in indexed.values():
        queue.sort(key=lambda f: (f["date"], f["id"]), reverse=True)
    for r in rows:
        stats, dependencies = {}, {}
        for side in ("home", "away"):
            team = r["state"][side]["team_id"]
            games = [f for f in indexed.get((r["league"], team), []) if f["date"] < r["date"]][:10]
            current_season = seasons[r["id"]]
            weights = [(.25 if g["season"] != current_season else 1.)*math.exp(
                -(original.state.parse_time(r["date"]+"T00:00:00").date()-
                  original.state.parse_time(g["date"]+"T00:00:00").date()).days/180) for g in games]
            recent, previous = games[:5], games[5:]
            def mean(gs, ws, function):
                return sum(function(g)*w for g, w in zip(gs, ws))/sum(ws) if ws else 0.
            support = min(sum(weights[:5]), sum(weights[5:]))
            reliability = support/(support+3) if len(recent) >= 3 and len(previous) >= 3 else 0.
            sx = mean(recent, weights[:5], lambda g: g["xf"])
            sa = mean(recent, weights[:5], lambda g: g["xa"])
            stats[side] = {
                "attack": (sx-mean(previous, weights[5:], lambda g: g["xf"]))*reliability,
                "defense": (sa-mean(previous, weights[5:], lambda g: g["xa"]))*reliability,
                "low_change": (mean(recent, weights[:5], lambda g: int(g["gf"]+g["ga"] <= 2))-
                               mean(previous, weights[5:], lambda g: int(g["gf"]+g["ga"] <= 2)))*reliability,
                "low": mean(recent, weights[:5], lambda g: int(g["gf"]+g["ga"] <= 2)),
                "scoring_excess": mean(recent, weights[:5], lambda g: g["gf"]-g["xf"])*sum(weights[:5])/(sum(weights[:5])+3),
                "conceding_excess": mean(recent, weights[:5], lambda g: g["ga"]-g["xa"])*sum(weights[:5])/(sum(weights[:5])+3),
                "result_gap": mean(recent, weights[:5], lambda g: (g["gf"]-g["ga"])-(g["xf"]-g["xa"])),
                "reliability": reliability,
                "venue_xgd": mean([g for g in recent if g["venue"] == side],
                                  [w for g, w in zip(recent, weights[:5]) if g["venue"] == side],
                                  lambda g: g["xf"]-g["xa"]),
            }
            dependencies[side] = {"ids": [g["id"] for g in games], "weights": weights,
                                  "recent_n": len(recent), "previous_n": len(previous),
                                  "reliability": reliability}
        h, a = stats["home"], stats["away"]
        r["values"] |= {
            "rolling_attack_change": h["attack"]-a["attack"],
            "rolling_defense_change": a["defense"]-h["defense"],
            "rolling_balance_change": (h["attack"]-h["defense"])-(a["attack"]-a["defense"]),
            "rolling_total_change": h["attack"]+a["attack"]+h["defense"]+a["defense"],
            "rolling_balance_abs_change": abs((h["attack"]-h["defense"])-(a["attack"]-a["defense"])),
            "rolling_low_score_change": (h["low_change"]+a["low_change"])/2,
            "rolling_low_score": (h["low"]+a["low"])/2,
            "rolling_support": min(h["reliability"], a["reliability"]),
            "rolling_scoring_excess": h["scoring_excess"]-a["scoring_excess"],
            "rolling_conceding_excess": a["conceding_excess"]-h["conceding_excess"],
            "rolling_result_content_gap": h["result_gap"]-a["result_gap"],
            "rolling_total_excess": h["scoring_excess"]+a["scoring_excess"]+h["conceding_excess"]+a["conceding_excess"],
            "rolling_excess_imbalance": abs(h["scoring_excess"]-a["scoring_excess"]),
            "rolling_venue_edge": h["venue_xgd"]-a["venue_xgd"],
        }
        r["rolling_evidence"] = dependencies
    return rows


def write_report(out, rows, predictions, summary, audit):
    lines = ["# 跨季衰减滚动状态增量", "",
             "基线为固定联赛组合142/257；257场保留。此前同季5＋5窗口可用仅27场，"
             "英超、法甲、德甲为0；本轮用球队ID匹配同联赛此前最多10场，"
             "旧赛季权重0.25、180天时间衰减、窗口支持度收缩。"
             "不跨联赛借用升级队数据，不把缺失窗口解释为状态稳定。"
             "[输入及逐条权重](input_rows.json)", "",
             "| 联赛 | 双方滚动趋势可用 | 基础命中 | 概率/命中均合格候选 |",
             "|---|---|---|---|"]
    for l, table in summary["leagues"].items():
        rs = [r for r in rows if r["league"] == l]
        lines.append(f"| {l} | {sum(r['values']['rolling_support'] > 0 for r in rs)}/{len(rs)} | "
                     f"{table['base']['hits']} | {', '.join(summary['league_qualified_fixed'][l]) or '无'} |")
    lines += ["", "旧赛季队员、教练和战术迁移仍是信息不确定性，衰减权重仅为研究假设。"
              "滚动进攻/防守变化、低比分趋势、进失球超额与净xG背离分组消融，"
              "各组L2=1/4，共6个候选；严格同联赛前日训练、原两场平局保护、"
              "目标市场最大概率≤65%、赛前盘口要求均继承上一轮。", "",
              "| 候选 | 命中/257 | NLL | Brier | 平局命中/误报 |",
              "|---|---|---|---|"]
    for name, m in summary["all"].items():
        lines.append(f"| {name} | {m['hits']} | {m['nll']:.6f} | {m['brier']:.6f} | {m['draw_hits']}/{m['draw_false_positives']} |")
    lines += ["", f"88日期折独立BFGS复拟合通过，真实拟合{audit['fitted_heads']}个头，"
              f"训练依赖{audit['training_dependencies']}条，最大误差{audit['maximum_refit_error']:.3g}；"
              "同日/未来目标标签污染、NumPy指标复算、源散列均通过。"
              "[核验](verification.json)[完整逐联赛统计](summary.json)", "",
              "结果为已观察历史队列研究，不是新的赛前冻结验收，不自动激活生产。", ""]
    (out/"report.md").write_text("\n".join(lines))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    original.GROUPS, original.SPECS = GROUPS, SPECS
    original.POLICY |= {"schema": "league_rolling_state_increment_v1", "groups": GROUPS, "specs": SPECS,
                        "old_season_weight": .25, "time_decay_days": 180, "max_prior_team_games": 10}
    original.inputs, original.write_report = inputs, write_report
    original.main(args.output.resolve(), args.verify)
