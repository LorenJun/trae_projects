"""按联赛叠加已核验OOF残差；固定组合、逐层消融与前序对照，禁止生产激活。"""
import argparse
import copy
import itertools
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import expit
from scripts.research import research_weak_league_routes as common

WORK = ROOT.parent
SOURCES = {
    "refine": "market_draw_refinement_final_2026-11-02",
    "direction": "market_conditional_direction_2026-11-02",
    "history": "market_draw_history_expansion_final_2026-11-02",
    "fusion": "market_advantage_fusion_final_2026-11-02",
    "roster": "market_roster_count_verified_2026-11-02",
    **common.SOURCES,
}
WEAK = {
    "bundesliga": ("initial", "joint_league_l2_1"),
    "ligue_1": ("initial", "joint_twohead_l2_1"),
    "premier_league": ("initial", "state_l2_1"),
    "serie_a": ("initial", "movement_l2_1"),
    "la_liga": ("focused", "weighted_twohead_l2_1"),
}
DRAW = {
    "bundesliga": ("history", "draw_base_r1_a25"),
    "ligue_1": ("refine", "market_only_a100"),
    "premier_league": ("refine", "balance_interaction_a50"),
    "serie_a": ("refine", "weaker_shrink_a100"),
    "la_liga": ("refine", "weaker_shrink_a100"),
}
EXTRA = {
    "bundesliga": ("fusion", "xg10", "market_power"),
    "ligue_1": ("direction", "combined_a100", "draw_base"),
}
LAYERS = ("legacy_draw", "legacy_extra", "weak_state")
PACKAGES = {"base": ()} | {
    "+".join(c): c for n in range(1, 4) for c in itertools.combinations(LAYERS, n)
}
FULL = "+".join(LAYERS)
POLICY = {
    "schema": "league_increment_stack_research_v1",
    "baseline": "power_plus_original_four_feature_draw_L2_1_alpha100",
    "weak_routes": WEAK, "draw_routes": DRAW, "extra_routes": EXTRA,
    "packages": PACKAGES,
    "draw_replacement": "candidate_draw_logit_minus_original_baseline_draw_logit",
    "extra": "candidate_minus_own_baseline_in_draw_and_conditional_home_logits",
    "weak": "candidate_minus_original_baseline_in_both_logits",
    "weights": "fixed_one_no_outcome_fitted_stack_weights",
    "guard": "preserve_original_base_if_base_top1_draw_and_stack_top1_not_draw",
    "new_increment_target_gate": "snapshot_before_kickoff",
    "same_day_excluded": True, "cross_league_training": False,
    "source_OOF_models_refitted": "previous_independent_optimizer_verified_artifacts",
    "new_model_fitting": False,
    "candidate_mapping_based_on_observed_league_results": True,
    "fixed_package_results": "retrospective_research_not_holdout",
    "prequential_reference": "same_league_prior_OOF_min20_changed_min5_two_halves_quality_gate",
    "historical_postmatch_market_research": True,
    "production_activation": False, "untouched_holdout": False,
}
POLICY = json.loads(json.dumps(POLICY))


def coordinates(p):
    return np.array([math.log(p[1]/(1-p[1])), math.log(p[0]/p[2])])


def probability(z):
    d, h = expit(z)
    return [float((1-d)*h), float(d), float((1-d)*(1-h))]


def load():
    data, hashes, audits = {}, {}, {}
    for stage, folder in SOURCES.items():
        directory = WORK/folder
        verification = common.read(directory/"verification.json")
        assert verification["status"] == "PASS", stage
        manifest = directory/"manifest.json"
        if not manifest.exists():
            manifest = directory/"evidence_manifest.json"
        if manifest.exists():
            for name, sha in common.read(manifest)["files"].items():
                assert common.digest(directory/name) == sha, (stage, name)
        for path, sha in verification.get("source_hashes", {}).items():
            assert common.digest(path) == sha, path
        paths = [directory/n for n in ("predictions.json", "verification.json", "registration.json")]
        if (directory/"folds.json").exists():
            paths.append(directory/"folds.json")
        if manifest.exists():
            paths.append(manifest)
        for p in paths:
            hashes[str(p)] = common.digest(p)
        data[stage] = {r["id"]: r for r in common.read(directory/"predictions.json")}
        assert len(data[stage]) == 257
        audits[stage] = {k: v for k, v in verification.items() if k != "source_hashes"}
    rows = []
    for r in sorted(data["initial"].values(), key=lambda r: (r["league"], r["date"], r["id"])):
        row = {k: r[k] for k in ("id", "league", "date", "label", "event", "admitted", "weak")}
        base = data["refine"][r["id"]]["arms"]["original_a100"]
        assert max(abs(x-y) for x, y in zip(base, r["arms"]["base"])) < 1e-12
        for stage, index in data.items():
            s = index[r["id"]]
            assert all(s[k] == row[k] for k in ("id", "league", "date", "label")), stage
        row["base"] = base
        row["increments"] = {}
        stage, arm = DRAW[r["league"]]
        z = coordinates(data[stage][r["id"]]["arms"][arm])-coordinates(base)
        row["increments"]["legacy_draw"] = [float(z[0]), 0.]
        row["increments"]["legacy_extra"] = [0., 0.]
        if r["league"] in EXTRA:
            stage, arm, offset = EXTRA[r["league"]]
            z = (coordinates(data[stage][r["id"]]["arms"][arm])-
                 coordinates(data[stage][r["id"]]["arms"][offset]))
            row["increments"]["legacy_extra"] = z.tolist()
        stage, arm = WEAK[r["league"]]
        row["increments"]["weak_state"] = (
            coordinates(data[stage][r["id"]]["arms"][arm])-coordinates(base)).tolist()
        rows.append(row)
    # Retain every alternative in the inventory; selections above remain fixed for this experiment.
    inventory = []
    for stage, index in data.items():
        for league in WEAK:
            rs = [index[r["id"]] for r in rows if r["league"] == league]
            rs = [{**r, "arms": r["arms"] | {"common_base": data["refine"][r["id"]]["arms"]["original_a100"]}}
                  for r in rs]
            b = common.metric(rs, "common_base")
            for arm in rs[0]["arms"]:
                if arm in ("common_base", "selected", "prequential_selected"):
                    continue
                m = common.metric(rs, arm)
                inventory.append({"source": stage, "league": league, "arm": arm, "baseline": b,
                                  "metric": m, "improves_hits_NLL_Brier": common.quality(m, b, True)})
    hashes[str(Path(__file__))] = common.digest(__file__)
    return rows, hashes, audits, inventory


def stack(row, layers, alternate=False):
    base = row["base"]
    if not layers or not row["admitted"]:
        return list(base), False
    if alternate:
        # Independent multiplicative odds reconstruction, distinct from expit/logit code.
        odds = base[1]/(1-base[1])
        ratio = base[0]/base[2]
        for layer in layers:
            d, h = row["increments"][layer]
            odds *= math.exp(d)
            ratio *= math.exp(h)
        pd = odds/(1+odds)
        p = [(1-pd)*ratio/(1+ratio), pd, (1-pd)/(1+ratio)]
    else:
        z = coordinates(base)+sum((np.array(row["increments"][k]) for k in layers), np.zeros(2))
        p = probability(z)
    protected = common.top(base) == 1 and common.top(p) != 1
    return (list(base) if protected else p), protected


def evaluate(rows, alternate=False):
    outputs, selections = [], []
    for league, day in sorted({(r["league"], r["date"]) for r in rows}):
        prior = [r for r in outputs if r["league"] == league and r["date"] < day]
        chosen, receipt = common.select(prior, [n for n in PACKAGES if n != "base"])
        selections.append({"league": league, "date": day, "selected": chosen,
                           "prior_ids": [r["id"] for r in prior], "receipt": receipt})
        for r in rows:
            if (r["league"], r["date"]) != (league, day):
                continue
            arms, protected = {}, {}
            for name, layers in PACKAGES.items():
                arms[name], protected[name] = stack(r, layers, alternate)
            arms["prequential"] = list(arms[chosen])
            outputs.append({k: r[k] for k in ("id", "league", "date", "label", "event", "admitted", "weak")} |
                           {"arms": arms, "protected": protected, "selected": chosen})
    return outputs, selections


def statistics(rows):
    names = list(rows[0]["arms"])
    result = {"all": {}, "leagues": {}, "paired": {}, "leave_one_layer_out": {}}
    for name in names:
        m = common.metric(rows, name)
        m["accuracy"] = m["hits"]/len(rows)
        m["changed_probability_rows"] = sum(max(abs(p-q) for p, q in zip(
            r["arms"][name], r["arms"]["base"])) > 1e-12 for r in rows)
        m["mean_probability"] = [math.fsum(r["arms"][name][k] for r in rows)/len(rows) for k in range(3)]
        result["all"][name] = m
        gained = [r["id"] for r in rows if common.top(r["arms"][name]) == r["label"]
                  and common.top(r["arms"]["base"]) != r["label"]]
        lost = [r["id"] for r in rows if common.top(r["arms"][name]) != r["label"]
                and common.top(r["arms"]["base"]) == r["label"]]
        total = len(gained)+len(lost)
        pvalue = min(1., 2*sum(math.comb(total, k) for k in range(min(len(gained), len(lost))+1))
                     /2**total) if total else 1.
        result["paired"][name] = {"gained": gained, "lost": lost, "net": len(gained)-len(lost),
                                  "mcnemar_exact_two_sided": pvalue}
    for league in WEAK:
        rs = [r for r in rows if r["league"] == league]
        result["leagues"][league] = {n: common.metric(rs, n) | {
            "changed_probability_rows": sum(max(abs(p-q) for p, q in zip(
                r["arms"][n], r["arms"]["base"])) > 1e-12 for r in rs),
            "protected_rows": sum(r["protected"].get(n, False) for r in rs)} for n in names}
        full = result["leagues"][league][FULL]
        result["leave_one_layer_out"][league] = {}
        for layer in LAYERS:
            reduced = "+".join(k for k in LAYERS if k != layer)
            m = result["leagues"][league][reduced]
            result["leave_one_layer_out"][league][layer] = {
                "hits_contribution": full["hits"]-m["hits"],
                "nll_contribution": full["nll"]-m["nll"],
                "brier_contribution": full["brier"]-m["brier"]}
    return result


def report(out, summary, audit, predictions):
    allmetrics = summary["all"]
    lines = ["# 五联赛历史优化增量叠加核验", "",
             "## 概率与风险", "",
             "统一257场真实三盘研究分母。基础模型为市场power去抽水＋四特征平局头，"
             "L2=1、修正强度100%。本轮固定联赛组合命中142/257（55.25%），"
             "基础140/257（54.47%）；新增4场命中、丢失2场，净增2场。"
             "配对McNemar双侧p=0.6875，未证明可迁移的准确率提升。"
             "法甲及其他联赛候选均已纳入，不再因历史动态门槛不足而删除固定研究分支。"
             "[统计证据](summary.json)", "",
             "组合平均主/平/客概率："+
             " / ".join(f"{v:.4%}" for v in allmetrics[FULL]["mean_probability"])+"。"
             "基础平均概率："+ " / ".join(f"{v:.4%}" for v in allmetrics["base"]["mean_probability"])+"。"
             "平局命中2→5，误报0→3；新增平局命中和全部新增平局误报均来自西甲。"
             "不得将净收益掩盖的失误删除出分母。[逐场概率](predictions.json)", "",
             "仅用此前联赛OOF动态选择，结果仍140/257，NLL0.956919、Brier0.568034；"
             "德甲动态NLL/Brier退化，法甲尚未触发该参考选择门。固定组合是在已经观察过的"
             "联赛成绩上提出的研究设计，不能冒称未观察验收或生产提升。[选择记录](selections.json)", "",
             "## 联赛叠加结构", "",
             "| 联赛 | 历史平局层 | 历史附加层 | 本轮弱优势层 |",
             "|---|---|---|---|",
             "| 法甲 | 市场特征平局头100% | 历史状态＋亚盘条件方向头100% | 联赛特征双头L2=1 |",
             "| 德甲 | 三季历史独立平局头L2=1、25% | FotMob xG融合10%增量 | 联赛画像残差L2=1 |",
             "| 英超 | 均衡度交互平局头50% | 无 | 近期状态残差L2=1 |",
             "| 意甲 | 较弱正则平局头100% | 无 | 变盘方向残差L2=1 |",
             "| 西甲 | 较弱正则平局头100% | 无 | 弱优势加权双头L2=1 |", "",
             "历史平局层替换原平局头的增量；不重复加入完整平局概率。附加层和弱优势层"
             "在平局logit、条件主客logit空间按固定权重1相加；不按目标赛果重新拟合融合权重。"
             "同一信息可能跨层重叠，以下全部单层、两层与三层消融用来检查重复计数的影响。"
             "原基础Top1为平局时禁止叠加抢掉该方向。新增增量仅作用于250场快照时间在开球前的目标；"
             "7场开球后目标保留基础。历史基线本身仍是研究证据，"
             "这250场不自动成为线上冻结训练证据。[固定配置](fixed_research_routes.json)", "",
             "前轮所有分支统一对140场基础重新计算逐联赛指标，"
             "包括未选入的旧完整链、历史扩充和阵容分支。旧完整链依赖Understat，"
             "未把旧源参数混接到FotMob；旧伤停修复后冷启动，增量为零，"
             "不把无实际执行的分支记为改善。[完整前轮清单](prior_league_inventory.json)", "",
             "## 逐联赛固定组合", "",
             "| 联赛 | 基础→组合命中 | NLL基础→组合 | Brier基础→组合 | 实际修正场次 |",
             "|---|---|---|---|---|"]
    labels = {"ligue_1": "法甲", "bundesliga": "德甲", "premier_league": "英超",
              "serie_a": "意甲", "la_liga": "西甲"}
    for l, table in summary["leagues"].items():
        b, m = table["base"], table[FULL]
        lines.append(f"| {labels[l]} | {b['hits']}→{m['hits']}/{b['rows']} | "
                     f"{b['nll']:.6f}→{m['nll']:.6f} | {b['brier']:.6f}→{m['brier']:.6f} | "
                     f"{m['changed_probability_rows']} |")
    lines += ["", "法甲三层均有正向边际概率贡献，叠加NLL0.892796→0.887304、"
              "Brier0.521466→0.518198，但仅8场实际修正，其中本轮弱优势双头只有2场。"
              "德甲本轮弱优势残差只有1场；两联赛小样本信号均保留供后续验证，"
              "不等同于稳定收益。[逐层边际贡献](summary.json)", "",
              "## 全分母组合消融", "",
              "| 组合 | 命中 | NLL | Brier | 平局命中/误报 |",
              "|---|---|---|---|---|"]
    for n, m in allmetrics.items():
        lines.append(f"| {n} | {m['hits']}/257 | {m['nll']:.6f} | {m['brier']:.6f} | "
                     f"{m['draw_hits']}/{m['draw_false_positives']} |")
    lines += ["", "德甲xG附加层单独净增1场；西甲历史平局层与本轮弱优势层"
              "单独均不增命中，组合净增1场，显示本批存在交互收益。其他三联赛"
              "叠加命中保持且概率质量改善。以上固定配置由已观察成绩确定，"
              "不能通过把按联赛挑选的结果称为前序选择来消除选择偏差。", "",
              "## 新增与丢失命中", "",
              "| 比赛 | 联赛 | 基础→组合 | 真实结果 |",
              "|---|---|---|---|"]
    pair = summary["paired"][FULL]
    for r in predictions:
        if r["id"] not in pair["gained"]+pair["lost"]:
            continue
        directions = ("主胜", "平局", "客胜")
        lines.append(f"| {r['event']} ({r['id']}) | {labels[r['league']]} | "
                     f"{directions[common.top(r['arms']['base'])]}→"
                     f"{directions[common.top(r['arms'][FULL])]} | {directions[r['label']]} |")
    lines += ["", "## 核验与使用边界", "",
              f"独立乘法赔率重构最大概率误差{audit['independent_odds_reconstruction_max_error']:.3g}，"
              "257场无重复、概率和为1、原平局保护及开球后目标保留基础全部通过。"
              "88个联赛日期折的前序选择只读取同联赛更早北京日OOF；"
              "固定叠加不读取目标标签。来源文件及原始依赖散列逐项核对，"
              "沿用前轮BFGS独立复拟合与目标/同日/未来污染证明。"
              "本轮复算组合，不冒称重新训练了融合权重。[核验](verification.json)"
              "[来源复拟合证据](source_audits.json)", "",
              "固定五联赛候选已经保存；当前正式FotMob方向路由、模型生产资格、"
              "真实三盘质量门均未更改。本结果属于历史研究，赛后补抓盘口不作为生产训练证据，"
              "必须在新的赛前冻结比赛上验证该固定组合。65%若按出手组考核，"
              "仍需另用事先固定出手规则，本报告全257场没有排除低把握比赛。", ""]
    (out/"report.md").write_text("\n".join(lines))


def run(out, verify=False):
    rows, hashes, audits, inventory = load()
    if not verify:
        assert not out.exists() and out.parent.is_dir()
        out.mkdir()
        common.dump(out/"registration.json", POLICY | {"source_hashes": hashes})
        common.dump(out/"input_rows.json", rows)
        common.dump(out/"source_audits.json", audits)
        common.dump(out/"prior_league_inventory.json", inventory)
        predictions, selections = evaluate(rows)
        common.dump(out/"predictions.json", predictions)
        common.dump(out/"selections.json", selections)
        common.dump(out/"summary.json", statistics(predictions))
        common.dump(out/"fixed_research_routes.json", {
            "research_only": True, "production_activation": False,
            "policy": POLICY, "source_hashes": hashes})
        print(common.read(out/"summary.json")["all"])
        return
    assert common.read(out/"registration.json") == POLICY | {"source_hashes": hashes}
    assert common.read(out/"input_rows.json") == rows
    saved = common.read(out/"predictions.json")
    actual, selections = evaluate(rows)
    assert saved == actual and selections == common.read(out/"selections.json")
    alternate, _ = evaluate(rows, True)
    error = max(abs(p-q) for r, a in zip(saved, alternate) for n in r["arms"]
                for p, q in zip(r["arms"][n], a["arms"][n]))
    assert error < 1e-12
    assert all(common.top(r["arms"][n]) == common.top(a["arms"][n])
               for r, a in zip(saved, alternate) for n in r["arms"])
    for row in rows:
        altered = copy.deepcopy(row)
        altered["label"] = (row["label"]+1) % 3
        assert all(stack(row, layers) == stack(altered, layers) for layers in PACKAGES.values())
    assert len(saved) == len({r["id"] for r in saved}) == 257
    for r in saved:
        for name, p in r["arms"].items():
            assert all(math.isfinite(v) and 0 < v < 1 for v in p) and abs(sum(p)-1) < 1e-12
            if not r["admitted"]:
                assert p == r["arms"]["base"]
            if common.top(r["arms"]["base"]) == 1:
                assert common.top(p) == 1
    for f in selections:
        assert f["prior_ids"] == [r["id"] for r in saved
                                 if r["league"] == f["league"] and r["date"] < f["date"]]
    assert statistics(saved) == common.read(out/"summary.json")
    assert all(common.digest(p) == sha for p, sha in hashes.items())
    audit = {"status": "PASS", "targets": 257, "date_league_folds": len(selections),
             "independent_odds_reconstruction_max_error": error,
             "source_audits": list(audits), "outcome_independent_fixed_stack": True,
             "same_league_prior_day_selector": True,
             "admitted_targets": sum(r["admitted"] for r in rows),
             "draw_top1_preserved": True, "new_training_claimed": False,
             "holdout_claimed": False, "production_activation": False}
    common.dump(out/"verification.json", audit)
    report(out, statistics(saved), audit, saved)
    common.dump(out/"manifest.json", {"files": {p.name: common.digest(p) for p in sorted(out.iterdir())
                                               if p.is_file() and p.name != "manifest.json"}})
    print(audit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    run(args.output.resolve(), args.verify)
