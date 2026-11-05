"""Read-only attribution of missed draws from frozen model stages and source formulas."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.prediction_evidence import probabilities
from ml_prediction_models import MultiModelFusion
from validate_league_draw_models import LEAGUES, CN, load, digest, scores


def top(p):
    return max(range(3), key=p.__getitem__)


def rank_draw(p):
    return sorted(range(3), key=lambda i: (-p[i], i)).index(1)+1


def extract(source):
    rows = []
    blocked = 0
    for league in LEAGUES:
        for match in load(source/f"latest_{league}.json.gz")["matches"]:
            record = match["record"]
            if not record["after_gate"]["passed"]:
                blocked += 1
                continue
            arm = match["arms"]["after"]
            core, audit = arm["core"], arm["context_audit"]
            fusion = core["fusion_result"]
            execution = audit["execution_provenance"]["stages"]
            # model_only/market are input branches, not later execution stages.
            stage_names = ["model_only", "market_fused"] + [
                k for k in execution if k not in ("model_only", "market", "market_fused")]
            stage_ps = {k: probabilities(execution[k]) for k in stage_names}
            assert all(p is not None for p in stage_ps.values())
            hg, ag = map(int, record["actual"].split("-"))
            models = {k: probabilities(v) for k, v in fusion["all_models"].items()}
            assert all(p is not None for p in models.values())
            weights = fusion["component_audit"]["effective_weights"]
            # Independent cross-check: weighted component probabilities reconstruct fusion.
            reconstructed = [sum(weights.get(k, 0)*p[i] for k, p in models.items()) for i in range(3)]
            assert max(abs(a-b) for a, b in zip(reconstructed, stage_ps["model_only"])) < 1e-5
            final = probabilities(core["final_probabilities"])
            assert max(abs(a-b) for a, b in zip(final, stage_ps["final"])) < 1e-9
            draw_stages = [k for k in stage_names if top(stage_ps[k]) == 1]
            transitions = []
            for before, after in zip(stage_names, stage_names[1:]):
                if top(stage_ps[before]) == 1 and top(stage_ps[after]) != 1:
                    transitions.append({"from": before, "to": after,
                                        "before": stage_ps[before], "after": stage_ps[after]})
            rejected = [e for e in audit["adjustment_ledger"]["entries"]
                        if e.get("top_candidate") == "draw" and e.get("top_after") != "draw"]
            rows.append({"id": record["match_id"], "league": league, "date": record["date"],
                         "home": record["home"], "away": record["away"], "score": record["actual"],
                         "y": 0 if hg > ag else 1 if hg == ag else 2,
                         "prematch_capture": record["prematch_capture"], "models": models,
                         "weights": weights, "market": probabilities(execution["market"]),
                         "stages": stage_ps, "stage_order": stage_names, "final": final,
                         "model_only": stage_ps["model_only"], "market_fused": stage_ps["market_fused"],
                         "ever_draw_top1": bool(draw_stages), "draw_stages": draw_stages,
                         "draw_lost_transitions": transitions, "rejected_draw_candidates": rejected,
                         "audit": {k: audit.get(k) for k in (
                             "draw_confirmation_guard", "draw_proximity_promotion", "draw_promote",
                             "league_final_direction_guard", "goal_generation", "lambda_recent_form",
                             "ewma_form", "attack_defense_evidence", "outcome_probability_calibration",
                             "applied_weights", "fusion_component_audit", "league_strategy_policy",
                             "draw_mass_attribution", "home_form", "away_form")},
                         "home_lambda": core["home_lambda"], "away_lambda": core["away_lambda"]})
    assert len({r["id"] for r in rows}) == len(rows)
    return rows, blocked


def describe(rows):
    actual_draws = [r for r in rows if r["y"] == 1]
    missed = [r for r in actual_draws if top(r["final"]) != 1]
    stages = {}
    names = sorted({k for r in rows for k in r["stages"]})
    for name in names:
        available = [{**r, name: r["stages"][name]} for r in rows if name in r["stages"]]
        stages[name] = scores(available, name)
    models = {}
    for name in sorted({k for r in rows for k in r["models"]}):
        available = [{**r, name: r["models"][name]} for r in rows if name in r["models"]]
        m = scores(available, name)
        m["maximum_draw_probability"] = max(r[name][1] for r in available)
        m["actual_draw_rank_counts"] = dict(Counter(rank_draw(r[name]) for r in available if r["y"] == 1))
        models[name] = m
    input_counts = Counter()
    missing_input_draws = Counter()
    for r in rows:
        a = r["audit"]
        flags = {
            "recent_lambda_missing": (a.get("lambda_recent_form") or {}).get("reason") == "missing_recent_signals",
            "both_ewma_observed": all((a.get("ewma_form") or {}).get(s, {}).get("available") for s in ("home", "away")),
            "both_goal_factors_observed": all((a.get("attack_defense_evidence") or {}).get(s, {}).get("sample_size", 0) > 0 for s in ("home", "away")),
            "xg_blend_zero": (a.get("league_strategy_policy") or {}).get("xg_blend_weight") == 0,
            "fusion_learning_disabled": not (a.get("applied_weights") or {}).get("conditional_fusion_learning", {}).get("enabled"),
            "bayesian_draw_below_prior": r["models"].get("bayesian", [0, 1, 0])[1] < .27,
            "both_form_equals_three": a.get("home_form") == a.get("away_form") == 3,
        }
        input_counts.update(k for k, v in flags.items() if v)
        if r["y"] == 1:
            missing_input_draws.update(k for k, v in flags.items() if v)
    transitions = Counter(t["to"] for r in missed for t in r["draw_lost_transitions"])
    rejected = Counter(e["reason"] for r in rows for e in r["rejected_draw_candidates"])
    return {"n": len(rows), "actual_draws": len(actual_draws), "missed_draws": len(missed),
            "actual_draw_never_top1": sum(not r["ever_draw_top1"] for r in actual_draws),
            "missed_draw_ever_top1": sum(r["ever_draw_top1"] for r in missed),
            "draw_top1_lost_events_on_missed": dict(transitions), "rejected_draw_candidates": dict(rejected),
            "model_draw_rank_actual": dict(Counter(rank_draw(r["model_only"]) for r in actual_draws)),
            "final_draw_rank_actual": dict(Counter(rank_draw(r["final"]) for r in actual_draws)),
            "stages": stages, "components": models, "inputs": dict(input_counts),
            "inputs_on_actual_draws": dict(missing_input_draws),
            "confirmation_reasons_on_actual_draws": dict(Counter(
                (r["audit"].get("draw_confirmation_guard") or {}).get("reason") for r in actual_draws)),
            "proximity_reasons_on_actual_draws": dict(Counter(
                (r["audit"].get("draw_proximity_promotion") or {}).get("reason") for r in actual_draws)),
            "all_metrics": {k: scores(rows, k) for k in ("model_only", "market", "market_fused", "final")}}


def forensic_checks(rows):
    from types import SimpleNamespace
    from domain.inference_lambda_calib import _LambdaCalibMixin
    mismatch = []
    for r in rows:
        old = (r["audit"].get("draw_mass_attribution") or {})
        if old.get("available") and abs(old["stages"]["fusion_draw"]-r["market_fused"][1]) > 1e-5:
            mismatch.append(r["id"])
    example = next(r for r in rows if all((r["audit"].get("ewma_form") or {}).get(s, {}).get("available")
                                        for s in ("home", "away")))
    policy = example["audit"]["league_strategy_policy"]
    context = {"league_strategy_policy": policy}
    stub = SimpleNamespace(_to_float=lambda x: float(x) if x is not None else None)
    kwargs = {"league_code": example["league"], "base_home_lambda": 1.2,
              "base_away_lambda": 1.1, "per_team_baseline": 1.3, "home_advantage": 1.12}
    original = _LambdaCalibMixin._apply_recent_form_lambda(stub, analysis_context=context, **kwargs)
    mapped = dict(context)
    for side in ("home", "away"):
        e = example["audit"]["ewma_form"][side]
        assert all(m["date"] < example["date"] for m in e["recent_matches"])
        mapped[f"{side}_gf5"] = e["ewma"]["gf_5"]
        mapped[f"{side}_ga5"] = e["ewma"]["ga_5"]
        mapped[f"{side}_recent_sample"] = e["windows"]["n5"]
    candidate = _LambdaCalibMixin._apply_recent_form_lambda(stub, analysis_context=mapped, **kwargs)
    assert original[2]["reason"] == "missing_recent_signals"
    assert candidate[2]["applied"]
    return {"old_draw_mass_fusion_mismatch_n": len(mismatch), "mismatch_ids": mismatch,
            "recent_mapping_probe": {"match_id": example["id"], "original": original,
                                      "candidate_with_explicit_fields": candidate,
                                      "evidence_role": "wiring_demonstration_not_accuracy_ablation"},
            "actual_draw_with_any_component_draw_top1": sum(
                r["y"] == 1 and any(top(p) == 1 for p in r["models"].values()) for r in rows)}


def render_report(result, rows):
    s = result["cohorts"]["all_complete"]["overall"]
    actual = Counter(r["y"] for r in rows)
    metrics = s["all_metrics"]
    lines = ["# 平局漏判的基础模型与执行路径归因", "",
        "本轮为只读诊断，不修改生产概率、模型权重或护栏。"
        "390场数据来自留存历史复算，不作为新赛前同版本收益验收；3场三盘不全仍排除。",
        "直接使用execution_provenance.stages和完整账本复核，不用旧draw_mass_attribution猜测阶段贡献。", "",
        "## 概率与错误位置", "",
        "| 来源 | 平局平均概率 | 全体首选命中 | 平局首选数 | 实际平局命中 |",
        "|---|---:|---:|---:|---:|"]
    for label, name in (("基础融合", "model_only"), ("真实市场", "market"),
                        ("模型＋市场融合", "market_fused"), ("最终", "final")):
        m = metrics[name]
        lines.append(f"| {label} | {m['mean_draw']:.2%} | {m['hits']}/{m['n']} | "
                     f"{m['draw_picks']} | {m['draw_hits']}/{m['actual_draws']} |")
    lines += ["", f"实际平局率{actual[1]/len(rows):.2%}。"
        "基础融合没有首选平局；94场实际平局中80场把平局排第三、14场排第二。"
        "最终4场命中，37场排第二、53场仍排第三。",
        "90场最终漏判平局在已记录的执行阶段中均未成为首选，"
        "没有发现先正确首选平局、后来执行护栏导致最终漏判的比赛。"
        "这不包括未执行的候选；账本拒绝平局候选的3场实际平局单独列在后文。",
        "已记录阶段首选不包含函数内部所有瞬时状态，不能据此宣称任何护栏都无影响。",
        "", "## 分联赛：基础融合已在哪里选错", "",
        "| 联赛 | 实平 | 原模型平局第2/第3 | 最终平局命中 | 漏判中阶段曾首选平局 |",
        "|---|---:|---:|---:|---:|"]
    for league, m in result["cohorts"]["all_complete"]["leagues"].items():
        ranks = m["model_draw_rank_actual"]
        final = m["all_metrics"]["final"]
        lines.append(f"| {CN[league]} | {m['actual_draws']} | "
                     f"{ranks.get(2, 0)}/{ranks.get(3, 0)} | {final['draw_hits']} | "
                     f"{m['missed_draw_ever_top1']} |")
    lines += ["", "赛前采集子集364场、87场平局，最终4场命中、83场漏判，"
        "83场也均未在记录阶段成为平局首选。结论不依赖晚采集的26场。", "",
        "## 根因一：五个组件的公式不能首选平局", "",
        "Elo/Glicko平局项是0.28×exp(-实力差/250)，真实最大为28%；"
        "LR为0.30×exp(-abs(score)×1.5)，RF与Expert最大也为30%。"
        "代码中的32%或34%截断上限并不能突破前面的实际最大值。",
        "若D<1/3，则max(H,A)≥(1-D)/2>D，因此这些组件对任何有效输入都无法首选平局。",
        "对称输入复现：Elo/Glicko为36%/28%/36%；LR/RF/Expert为35%/30%/35%。"
        "它们实际上以强弱二分类打分后补经验平局项，没有拟合独立的平局条件。",
        "五项占常规默认权重54.5%（意甲LR已停用，不能把该比例照搬意甲）。"
        "这限制的是单组件，并非数学上证明任何融合都不可能首选平局。",
        "", "| 组件 | n | 平局首选 | 命中实平 | 样本最高平局概率 |",
        "|---|---:|---:|---:|---:|"]
    for name, m in s["components"].items():
        lines.append(f"| {name} | {m['n']} | {m['draw_picks']} | {m['draw_hits']} | "
                     f"{m['maximum_draw_probability']:.2%} |")
    lines += ["",
        "Poisson/DC/xG组件只在少量极低进球或特定分布场景能首选平局。"
        f"94场实际平局中，仅{result['forensics']['actual_draw_with_any_component_draw_top1']}场"
        "被至少一个组件首选平局；这些信号全部未穿透基础加权融合。",
        "贝叶斯组件本批377/390场的平局低于27%先验；输入是"
        "1-home_strength/100-away_strength/100，双方强度之和超过100时会被下限夹成极小值。"
        "该项没有直接使用历史实际平局频率作似然。377场低于先验不等于377场输入都为负，"
        "不能把这两个计数混为一谈。",
        "", "## 根因二：近期攻防数据存在，专用λ路径未接通", "",
        "376/390场已观察到双方EWMA近期数据；89/94场实际平局也有双方数据。"
        "390/390场lambda_recent_form却均返回missing_recent_signals。",
        "生产器读取顶层home_gf5/home_ga5/away_gf5/away_ga5与recent_sample，"
        "来源保存于ewma_form.<side>.ewma.gf_5/ga_5及windows.n5，缺少显式映射。",
        "用实际冻结窗口做只读复现：缺少顶层字段时不应用，显式提供后同一函数可应用。"
        "这只证明接线缺口；EWMA均值和最近5场算术均值定义不同，修复应先确定输入契约。",
        "325/390场已有另一条真实历史攻防倍率路径，不能把本问题描述成全部模型不读任何历史赛果。"
        "该路径仍会使用赛前近期历史，但无法替代未接通的近期变化窗口。",
        "", "## 根因三：融合xG同源、真实xG陈旧，权重没有学到条件贡献", "",
        "inference.py把home_lambda×0.8和away_lambda×0.8传给融合xG，"
        "组件再走Poisson；不是额外独立的真实xG观测。"
        "真实Understat数据可在上游队力层使用，不能称为整条链完全没有真实xG。"
        "本地队级xG文件仍停留2025赛季，且130/390场策略xg_blend_weight为0，"
        "新赛季近期状态的独立信息不足。上轮新取385场xG留在研究来源目录，未覆盖生产。",
        "390/390场条件融合学习均未启用，原因是认证同版本配对证据不足。"
        "因此当前以默认权重运行，多个共享强弱/λ输入的组件不能自动学会"
        "在某个联赛、某类盘口下让平局信号取得主导。证据不足时保持门控正确，不能为了提平降低门槛。",
        "", "## 后处理影响：有门槛，但不是本批90场漏判的最大来源", "",
        "93/94场实际平局在draw_confirmation_guard处返回not_draw_top1，"
        "说明它主要确认已有首选平局，无法发现大部分基础漏判。"
        "接近平局提升还受主场/中立场、第二排名和概率差门槛限制。",
        "安全账本拒绝过15个平局首选候选，其中3场为实际平局：", "",
        "| 比赛 | 实际 | 阶段 | 拒绝/约束原因 | 候选平局→执行后平局 |",
        "|---|---|---|---|---:|"]
    for r in rows:
        if r["y"] != 1:
            continue
        for e in r["rejected_draw_candidates"]:
            lines.append(f"| {r['home']}—{r['away']} | {r['score']} | {e['stage']} | {e['reason']} | "
                         f"{e['candidate']['draw']:.2%}→{e['after']['draw']:.2%} |")
    lines += ["",
        "另外12个被约束的平局候选为非平局。全部放开不能被当成只救3场的无损修复；"
        "这只是局部候选对照，后续会继续处理，不能据此直接算最终净收益。",
        "温度和Top1校准保持argmax，能改变置信度，无法修复基础首选方向。", "",
        "## 诊断自身也有错误", "",
        f"西甲旧draw_mass_attribution有{result['forensics']['old_draw_mass_fusion_mismatch_n']}场"
        "fusion_draw与真实market_fused阶段不一致。调用传入的是final_prob，"
        "后续诊断又读取经常缺失的adjusted_probabilities，回退导致多个阶段被写成同一个数。"
        "必须以执行阶段与账本为准，否则会误以为前面没变化、只有最后一步吃掉平局。",
        "", "## 修改优先级", "",
        "1. 修复近期攻防字段契约和诊断阶段读取，补齐可信新赛季xG；每个输入明确来源、样本量与截止日。",
        "2. 为各联赛训练能表达平局条件的真正三分类或平局条件模型，"
        "研究低总球僵持与高总球对攻两种路径，减少同源组件重复计权。"
        "使用真实长历史和严格逐日验证，不能简单把0.28改为0.36。",
        "3. 用新赛前同版本证据验证条件融合；最后再调整平局进入/退出与账本规则，"
        "同时报告首选命中、平局精确率/召回、NLL、Brier及非平局误伤。",
        "平局低召回本身不证明概率不校准：足球市场中D通常不是最高单项，"
        "按argmax选单一方向自然可能很少押平。目标是识别条件增益且提高整体预测质量，"
        "不能让平局首选数量机械接近实际平局数量。",
        "", "## 复现与边界", "",
        "metrics.json包含全体及赛前采集子集、联赛、组件、阶段、输入计数和源码/输入SHA256。"
        "draw_cases.csv/jsonl保留全部94场实际平局与阶段链，包含未命中和命中，未按结论挑案例。",
        "全部390场组件加权概率重建与最终阶段一致性检查通过，输入哈希前后未变。",
        "重建历史仍继承此前发现的时间/证据隔离风险；本报告定位代码与已存结果的机制，"
        "不估计未来收益或声称修复后会必然命中更多场。",
        "", "```bash",
        "../.venv/bin/python3 -B scripts/diagnose_draw_failures.py "
        "--source ../latest_code_accuracy_2026-10-28 --output ../draw_failure_diagnosis_2026-10-28",
        "```", ""]
    return "\n".join(lines)


def formula_probe():
    fusion = MultiModelFusion()
    elo, glicko = fusion.models["elo"], fusion.models["glicko"]
    args = (50, 50, 3, 3, 0, 0, 0, 0, 0, 75, 75)
    examples = {
        "elo": elo.predict_match("H", "A", home_advantage=0),
        "glicko": glicko.predict_match("H", "A", home_advantage=0),
        "logistic_regression": fusion.models["logistic_regression"].predict(*args, venue_neutral=True),
        "random_forest": fusion.models["random_forest"].predict(50, 50, 3, 3),
        "expert": fusion._expert_system(50, 50, 3, 3, 0, 0, {})}
    assert all(top(probabilities(p)) != 1 for p in examples.values())
    caps = {"elo": .28, "glicko": .28, "logistic_regression": .30, "random_forest": .30, "expert": .30}
    return {"symmetric_examples": examples, "analytic_draw_caps": caps,
            "default_weight_never_draw_components": sum(MultiModelFusion.MODEL_WEIGHTS[k] for k in caps),
            "proof": "If p_draw<1/3, max(p_home,p_away)>=(1-p_draw)/2>p_draw.",
            "note": "This restricts the individual components, not every possible multi-model mixture."}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paths = [args.source/f"latest_{l}.json.gz" for l in LEAGUES]
    hashes = {str(p): digest(p) for p in paths}
    rows, blocked = extract(args.source)
    args.output.mkdir(exist_ok=True)
    result = {"evidence_role": "historical_shadow_diagnostic_not_prospective_gain",
              "blocked": blocked, "input_sha256": hashes, "formula_probe": formula_probe(),
              "forensics": forensic_checks(rows),
              "cohorts": {}}
    for cohort, rs in (("all_complete", rows), ("prematch_capture", [r for r in rows if r["prematch_capture"]])):
        result["cohorts"][cohort] = {"overall": describe(rs),
                                     "leagues": {l: describe([r for r in rs if r["league"] == l]) for l in LEAGUES}}
    result["code_sha256"] = {str(p): digest(p) for p in (
        Path(__file__).resolve(), ROOT/"ml_prediction_models.py", ROOT/"domain/inference.py",
        ROOT/"domain/inference_draw_guard.py", ROOT/"domain/inference_lambda_calib.py",
        ROOT/"domain/inference_market.py")}
    assert {str(p): digest(p) for p in paths} == hashes
    result["verification"] = {"inputs_unchanged": True, "unique_records": len(rows),
                               "all_component_weighted_probabilities_reconstructed": True,
                               "final_stages_match_record": True, "formula_probe_passed": True}
    (args.output/"metrics.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    (args.output/"report.md").write_text(render_report(result, rows))
    with open(args.output/"draw_cases.jsonl", "w") as f:
        for r in rows:
            if r["y"] == 1:
                f.write(json.dumps(r, ensure_ascii=False)+"\n")
    fields = ["id", "league", "date", "home", "away", "score", "prematch_capture",
              "model_draw", "market_draw", "final_draw", "model_draw_rank", "final_draw_rank",
              "ever_draw_top1", "draw_lost_stages", "confirmation_reason"]
    with open(args.output/"draw_cases.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            if r["y"] != 1:
                continue
            w.writerow({**{k: r[k] for k in fields if k in r},
                "model_draw": r["model_only"][1], "market_draw": r["market"][1], "final_draw": r["final"][1],
                "model_draw_rank": rank_draw(r["model_only"]), "final_draw_rank": rank_draw(r["final"]),
                "draw_lost_stages": "|".join(t["to"] for t in r["draw_lost_transitions"]),
                "confirmation_reason": (r["audit"].get("draw_confirmation_guard") or {}).get("reason")})
    s = result["cohorts"]["all_complete"]["overall"]
    print(json.dumps({k: v for k, v in s.items() if k not in ("components", "stages")}, ensure_ascii=False, indent=2))
    print("components", json.dumps({k: {"n": v["n"], "draw_picks": v["draw_picks"], "draw_hits": v["draw_hits"],
                                        "max_draw": v["maximum_draw_probability"]} for k, v in s["components"].items()}))


if __name__ == "__main__":
    main()
