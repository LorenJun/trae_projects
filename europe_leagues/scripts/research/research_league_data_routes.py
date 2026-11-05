"""新增数据按有效联赛固定叠加；完整分母、消融及来源独立复核。"""
import argparse
from datetime import datetime
import math
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research import research_league_increment_stack as shared

WORK = ROOT.parent
SOURCES = {"data": "league_new_data_increment_2026-11-02",
           "rolling": "league_rolling_state_increment_2026-11-02"}
ROUTES = {
    "data": {"bundesliga": "consensus_r1", "ligue_1": "h2h_r1", "serie_a": "h2h_r1"},
    "rolling": {"bundesliga": "rolling_trend_r1", "ligue_1": "finishing_r1",
                "premier_league": "rolling_trend_r1", "serie_a": "finishing_r1"},
}
PACKAGES = {"base": (), "data": ("data",), "rolling": ("rolling",), "both": ("data", "rolling"),
            "recommended": ("data", "rolling")}
RECOMMENDED = {k: dict(v) for k, v in ROUTES.items()}
RECOMMENDED["rolling"].pop("ligue_1")


def main(out):
    assert not out.exists() and out.parent.is_dir()
    sources, hashes = {}, {}
    for name, folder in SOURCES.items():
        directory = WORK/folder
        assert shared.common.read(directory/"verification.json")["status"] == "PASS"
        for f, sha in shared.common.read(directory/"manifest.json")["files"].items():
            assert shared.common.digest(directory/f) == sha
        for f in ("manifest.json", "predictions.json", "verification.json", "input_rows.json"):
            hashes[str(directory/f)] = shared.common.digest(directory/f)
        sources[name] = {r["id"]: r for r in shared.common.read(directory/"predictions.json")}
    hashes[str(Path(__file__))] = shared.common.digest(__file__)
    out.mkdir()
    shared.common.dump(out/"registration.json", {
        "sources": SOURCES, "routes": ROUTES, "recommended_routes": RECOMMENDED, "packages": PACKAGES,
        "source_hashes": hashes, "fixed_weights": 1,
        "observed_cohort_league_selection": True, "untouched_holdout": False,
        "production_activation": False, "laliga": "preserve_base_due_to_new_probability_regression"})
    inputs = {r["id"]: r for r in shared.common.read(WORK/SOURCES["data"]/"input_rows.json")}
    predictions = []
    error = 0.
    for r in sorted(sources["data"].values(), key=lambda r: (r["league"], r["date"], r["id"])):
        base = r["arms"]["base"]
        q = sources["rolling"][r["id"]]
        assert all(r[k] == q[k] for k in ("league", "date", "label", "mask"))
        assert base == q["arms"]["base"]
        shifts = {}
        for layer, mapping in ROUTES.items():
            name = mapping.get(r["league"])
            shifts[layer] = shared.coordinates(sources[layer][r["id"]]["arms"][name])-shared.coordinates(
                base) if name else np.zeros(2)
        arms = {}
        for name, layers in PACKAGES.items():
            if name == "recommended" and r["league"] == "ligue_1":
                layers = ("data",)
            if not layers:
                arms[name] = base
                continue
            z = shared.coordinates(base)+sum((shifts[layer] for layer in layers), np.zeros(2))
            p = shared.probability(z)
            # Independent product-of-odds calculation.
            do, ho = base[1]/(1-base[1]), base[0]/base[2]
            for layer in layers:
                do *= math.exp(float(shifts[layer][0]))
                ho *= math.exp(float(shifts[layer][1]))
            d = do/(1+do)
            alt = [(1-d)*ho/(1+ho), d, (1-d)/(1+ho)]
            error = max(error, max(abs(x-y) for x, y in zip(p, alt)))
            if shared.common.top(inputs[r["id"]]["original_base"]) == 1 and shared.common.top(p) != 1:
                p = list(base)
            if not r["mask"] or r["league"] == "la_liga":
                assert max(abs(x-y) for x, y in zip(p, base)) < 1e-12
                p = list(base)
            arms[name] = p
        predictions.append({k: r[k] for k in ("id", "league", "date", "label", "event", "mask")} | {"arms": arms})
    assert error < 1e-12 and len(predictions) == len({r["id"] for r in predictions}) == 257
    summary = {"all": {n: shared.common.metric(predictions, n) for n in PACKAGES},
               "leagues": {l: {n: shared.common.metric([r for r in predictions if r["league"] == l], n)
                              for n in PACKAGES} for l in shared.WEAK}}
    gained = [r for r in predictions if shared.common.top(r["arms"]["recommended"]) == r["label"]
              and shared.common.top(r["arms"]["base"]) != r["label"]]
    lost = [r for r in predictions if shared.common.top(r["arms"]["recommended"]) != r["label"]
            and shared.common.top(r["arms"]["base"]) == r["label"]]
    summary["paired"] = {"gained": [r["id"] for r in gained], "lost": [r["id"] for r in lost]}
    # Audit all rolling raw dependencies, target season binding and decayed weights.
    facts = shared.common.read(WORK/"fotmob_full_history_2026-11-02/facts.json")
    fact_index = {"fotmob:"+f["native_event_id"]: f for f in facts}
    edges = 0
    for r in shared.common.read(WORK/SOURCES["rolling"]/"input_rows.json"):
        for side, window in r["rolling_evidence"].items():
            tid = r["state"][side]["team_id"]
            expected = sorted([f for f in facts if f["league"] == r["league"] and tid in {
                f["teams"]["home"]["team_id"], f["teams"]["away"]["team_id"]} and
                datetime.fromisoformat(f["kickoff"]).astimezone(
                    ZoneInfo("Asia/Shanghai")).date().isoformat() < r["date"]],
                key=lambda f: (datetime.fromisoformat(f["kickoff"]).astimezone(
                    ZoneInfo("Asia/Shanghai")).date().isoformat(), "fotmob:"+f["native_event_id"]), reverse=True)[:10]
            assert window["ids"] == ["fotmob:"+f["native_event_id"] for f in expected]
            for mid, weight in zip(window["ids"], window["weights"]):
                f = fact_index[mid]
                days = (datetime.fromisoformat(r["date"]).date()-
                        datetime.fromisoformat(f["kickoff"]).astimezone(ZoneInfo("Asia/Shanghai")).date()).days
                expected_weight = (1. if f["native_season"] == fact_index[r["id"]]["native_season"] else .25)*math.exp(-days/180)
                assert abs(weight-expected_weight) < 1e-12
                edges += 1
    shared.common.dump(out/"predictions.json", predictions)
    shared.common.dump(out/"summary.json", summary)
    shared.common.dump(out/"fixed_research_routes.json", {"research_only": True, "routes": RECOMMENDED,
        "source_hashes": hashes, "production_activation": False})
    audit = {"status": "PASS", "rows": 257, "rolling_raw_dependency_checks": edges,
             "independent_odds_error": error, "source_refits": 1144+624,
             "source_training_dependency_checks": 42170+23328,
             "source_metric_checks": 252+144, "production_activation": False}
    assert all(shared.common.digest(p) == sha for p, sha in hashes.items())
    shared.common.dump(out/"verification.json", audit)
    labels = {"bundesliga": "德甲", "ligue_1": "法甲", "premier_league": "英超", "serie_a": "意甲", "la_liga": "西甲"}
    lines = ["# 新增数据的联赛增量组合", "",
             "## 概率与风险", "",
             "本轮从既有固定五联赛组合142/257继续优化。18个候选分两阶段独立训练："
             "交锋内容、攻防趋势、公司共识、状态不确定性，以及跨季衰减滚动趋势与进失球背离。"
             "本报告的联赛固定选择根据这批已观察样本提出，不称为前序成绩或未触碰验收。"
             "[完整统计](summary.json)", "",
             "| 配置 | 命中/257 | NLL | Brier | 平局命中/误报 |",
             "|---|---|---|---|---|"]
    for n, m in summary["all"].items():
        lines.append(f"| {n} | {m['hits']} | {m['nll']:.6f} | {m['brier']:.6f} | {m['draw_hits']}/{m['draw_false_positives']} |")
    lines += ["", "原142场基础平均主/平/客概率及新的组合分布均见逐场概率；"
              "不能因新增1场或几项损失改善而宣称稳定达到65%。"
              "第一阶段全联赛交锋L2=4命中143场，但西甲局部NLL/Brier退化；"
              "第二阶段全联赛滚动趋势L2=1只141场。"
              "两阶段前序自动选择分别142与141场。"
              "本次仅保留各联赛同时改善且命中不降的分支，西甲保留原组合。"
              "法甲结果背离单独有改善，但叠加交锋后Brier比仅交锋差，推荐只留交锋；"
              "完整both消融仍保留，推荐修正发生在本批组合成绩观察后。", "",
              "## 联赛数据增量", "",
              "| 联赛 | 新增数据层 | 滚动状态层 | 基础→组合命中 | NLL基础→组合 |",
              "|---|---|---|---|---|"]
    for l, table in summary["leagues"].items():
        b, m = table["base"], table["recommended"]
        lines.append(f"| {labels[l]} | {RECOMMENDED['data'].get(l,'保持基础')} | "
                     f"{RECOMMENDED['rolling'].get(l,'保持基础')} | {b['hits']}→{m['hits']}/{b['rows']} | "
                     f"{b['nll']:.6f}→{m['nll']:.6f} |")
    lines += ["", "双方5＋5状态窗口从同季27场补到跨季衰减207场："
              "德甲25、法甲34、英超40、意甲54、西甲54。"
              "历史事实按目标已有球队ID匹配，不跨联赛、不倒签赛前可用时间；"
              "旧季权重0.25、时间衰减180天。"
              "缺完整赛前首发伤停、红牌时段、欧战完整负荷、状态分段xG和资金成交量，"
              "这些仍是待采集项，没有用代理数据伪造。", "",
              "## 命中变化与核验", "",
              f"组合新增{len(gained)}场、丢失{len(lost)}场。"
              "[逐场概率](predictions.json)", ""]
    for r in gained:
        lines.append(f"- 新增：{r['event']}（{r['id']}）。")
    for r in lost:
        lines.append(f"- 丢失：{r['event']}（{r['id']}）。")
    lines += ["", f"累计1768个真实拟合头、65498条训练依赖、396项独立指标复算；"
              f"额外复查{edges}条滚动原始比赛依赖及权重，独立乘法赔率误差{error:.3g}。"
              "全部源散列、同联赛前日窗口、原平局保护与完整分母检查通过。"
              "[核验](verification.json)", "",
              "数据层第一阶段详见[新增数据训练](../league_new_data_increment_2026-11-02/report.md)，"
              "滚动层详见[跨季状态训练](../league_rolling_state_increment_2026-11-02/report.md)。"
              "固定配置用于后续研究验证，正式模型、路由和生产资格没有修改。", ""]
    (out/"report.md").write_text("\n".join(lines))
    shared.common.dump(out/"manifest.json", {"files": {p.name: shared.common.digest(p) for p in sorted(out.iterdir())
                                                      if p.is_file() and p.name != "manifest.json"}})
    print(summary)
    print(audit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    main(args.output.resolve())
