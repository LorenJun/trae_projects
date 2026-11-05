"""完整因果研究回执的可重复只读审计与数值报告，不自动上线。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load


def render(workspace, number):
    directory = workspace/f"change_direction_round{number}_2026-10-31"
    verification = workspace/f"change_direction_round{number}_verification_2026-10-31.json"
    metrics = workspace/f"change_direction_round{number}_metrics_2026-10-31.json"
    risk_path = workspace/f"change_direction_round{number}_day_risk_audit_2026-10-31.json"
    v, m, risk = load(verification), load(metrics), load(risk_path)
    assert v["status"] == m["status"] == "PASS"
    assert risk["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    assert v["full_target_denominator"] == m["full_market_denominator"] == risk["full_target_denominator"] == 258
    assert v["complete_refits"] == v["all_fold_target_pollution"] == 264
    assert v["feature_future_pollution"] == 88
    assert v["full_raw_three_market_targets"] == 258
    checks = 0
    for hashes in (load(directory/"source_hashes.json"), m["source_hashes"], risk["source_hashes"]):
        for p, digest in hashes.items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
            checks += 1
    detail = risk["rounds"][str(number)]
    summary = load(directory/"summary.json")["overall"]
    measured = detail["overall"]["all"]
    rows = load(directory/"predictions.json")
    assert len(rows) == len({r["id"] for r in rows}) == 258
    assert set(summary) == set(measured)
    coverage = detail["independent_fold_coverage"]
    assert coverage["target_folds"] == 88 and coverage["all_target_ids_exactly_once"] == 258
    policy = load(directory/"policy.json")
    assert policy["full_target_denominator"] == 258 and policy["production_activation"] is False
    candidates = list(policy["specs"])
    candidates = [name+suffix for name in candidates for suffix in ("", "_market25", "_round94_25")]
    best = max(candidates, key=lambda name: measured[name]["hits"])
    best_m = measured[best]
    incumbent = measured["round94_best"]
    assert incumbent["hits"] == 153
    lines = [f"## 第{number}轮完整核验结果", "",
        f"全部258场、88个联赛日折的模型、历史依赖、三盘原文、概率和整日风险通过。"
        f"本轮新方案最高{best}为{best_m['hits']}/258（{best_m['accuracy']:.4f}%），"
        f"既有第94轮153/258（59.3023%）。超过65%至少需要168场，"
        f"本轮及既有基准中的最高仍差{max(0,168-max(153,best_m['hits']))}场。"
        "已反复查看的历史队列与补抓盘口不冒称独立留出或线上赛前冻结验收。", "",
        "| 固定方案 | 命中/258 | NLL | Brier | ECE10 | 较第94轮新增/丢失 |",
        "|---|---:|---:|---:|---:|---:|"]
    for name, values in measured.items():
        assert values["samples"] == 258
        assert all(values[k] == value for k, value in summary[name].items())
        lines.append(f"| {name} | {values['hits']} | {values['nll']:.6f} | "
            f"{values['brier']:.6f} | {values['ece10_descriptive']:.6f} | "
            f"{values['gain_vs_round94']}/{values['loss_vs_round94']} |")
    interval = detail["whole_day_bootstrap_descriptive"][best]
    ci = interval["accuracy_percentile95_percent"]
    delta = interval["accuracy_delta_vs_round94_percentile95_points"]
    confusion = best_m["confusion_actual_rows"]
    lines += ["", f"最高新方案较第94轮新增{best_m['gain_vs_round94']}、"
        f"丢失{best_m['loss_vs_round94']}，净变化{best_m['net_vs_round94']:+d}场；"
        f"主/平/客命中{confusion[0][0]}/{confusion[1][1]}/{confusion[2][2]}，"
        f"平局误报{best_m['draw_false_positives']}。概率质量与Top1分开报告，"
        "不根据事后联赛赢家拼接结论。",
        f"{interval['blocks']}个北京日、10000次整日bootstrap准确率95%描述区间"
        f"{ci[0]:.4f}%–{ci[1]:.4f}%，相对第94轮差值{delta[0]:+.4f}至{delta[1]:+.4f}个百分点。"
        "未校正所有历史轮次选择偏差，不是未来成功概率。",
        f"核验计数：{v['independent_opponent_states']}个独立历史对手状态、"
        f"{v['independent_residual_vectors']}个残差标量、"
        f"{v['independent_segment_posteriors']}个独立历史后验/趋势窗口、"
        f"{v['independent_nested_dependency_leaves']}条嵌套依赖、"
        "258个真实三盘原文、264主折重拟合及264目标结果污染不变、88未来污染不变、"
        f"{v['independent_scalers']}组缩放、{v['scalar_probabilities']}条标量概率、"
        f"{v['gradient_coordinates']}个梯度坐标。"
        f"{m['independent_probability_metric_groups']}组独立概率指标、"
        f"{risk['independent_scalar_metric_groups']}组独立风险指标、"
        f"{coverage['prior_date_league_identity_checks']}条训练日期/联赛身份与258目标恰好一次通过。",
        f"全部{len(measured)}行报告指标与风险原文一致，末次{checks}项来源散列一致。",
        f"[完整模型核验](computer://{verification})、[概率指标](computer://{metrics})、"
        f"[整日风险](computer://{risk_path})。未自动激活生产，完整目标尚未验收。", ""]
    return "\n".join(lines)


def execute(workspace, number, report, preview):
    text = render(workspace, number)
    if preview:
        print(text)
        return
    old = report.read_text()
    marker = "# 五联赛数据变化模型研究记录\n"
    assert old.startswith(marker) and text.splitlines()[0] not in old
    report.write_text(marker+"\n"+text+"\n"+old[len(marker):])
    assert text in report.read_text()
    print("REPORT_PASS", number, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--round", type=int, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.round, args.report.resolve(), args.preview)
