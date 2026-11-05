"""描述性平局倍率上界；使用赛后标签，绝不输出可部署阈值。"""
from collections import Counter
import argparse
from fractions import Fraction
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback

OUTPUT = WORK / "change_direction_draw_multiplier_ceiling_2026-11-01.json"
REPORT = WORK / "change_direction_draw_multiplier_ceiling_2026-11-01.md"


def counts(items, predictions):
    matrix = [[0] * 3 for _ in range(3)]
    for item, predicted in zip(items, predictions):
        matrix[item["label"]][predicted] += 1
    return {
        "hits": sum(matrix[c][c] for c in range(3)),
        "draw_predictions": sum(row[1] for row in matrix),
        "draw_hits": matrix[1][1],
        "draw_false_positives": matrix[0][1] + matrix[2][1],
        "confusion_matrix": matrix,
    }


def ceiling(rows, name):
    # Exact rational arithmetic avoids rounding-dependent boundary/tie decisions.
    items = []
    for row in rows:
        p = [Fraction.from_float(v) for v in row["arms"][name]]
        assert len(p) == 3 and all(v > 0 for v in p)
        assert abs(float(sum(p)) - 1) < 1e-10
        direction = 0 if p[0] >= p[2] else 2
        items.append({"p": p, "label": row["label"], "direction": direction,
                      "threshold": max(p[0], p[2]) / p[1]})
    levels = sorted({item["threshold"] for item in items})
    ordinary = counts(items, [max(range(3), key=lambda c: item["p"][c]) for item in items])
    state = [item["direction"] for item in items]
    curve = [{"level_index": -1, "position": "before_all", **counts(items, state)}]
    brute_checks = 0

    def independent(multiplier, expected):
        nonlocal brute_checks
        predicted = []
        for item in items:
            p = item["p"]
            scaled = [p[0], p[1] * multiplier, p[2]]
            predicted.append(max(range(3), key=lambda c: scaled[c]))
        assert predicted == expected
        brute_checks += len(items)
        return counts(items, predicted)

    assert independent(levels[0] / 2, state) == counts(items, state)
    for index, level in enumerate(levels):
        group = [j for j, item in enumerate(items) if item["threshold"] == level]
        at = list(state)
        for j in group:
            # H wins a H/D tie; D wins a D/A tie under the existing class order.
            at[j] = 0 if items[j]["direction"] == 0 else 1
        record = counts(items, at)
        assert independent(level, at) == record
        curve.append({"level_index": index, "position": "at", **record})
        for j in group:
            state[j] = 1
        between = (level + levels[index + 1]) / 2 if index + 1 < len(levels) else level * 2
        record = counts(items, state)
        assert independent(between, state) == record
        curve.append({"level_index": index, "position": "after", **record})
    best = max(record["hits"] for record in curve)
    best_counts = {
        (record["draw_predictions"], record["draw_hits"], record["draw_false_positives"])
        for record in curve if record["hits"] == best
    }
    assert curve[-1]["hits"] == sum(item["label"] == 1 for item in items)
    assert curve[0]["hits"] == sum(item["label"] == item["direction"] for item in items)
    assert best >= ordinary["hits"]
    # An unrestricted, label-aware draw selector is a different, looser bound.
    conditional_correct = curve[0]["hits"]
    unrestricted = conditional_correct + sum(item["label"] == 1 for item in items)
    assert best <= unrestricted
    return {
        "denominator": len(items), "ordinary": ordinary,
        "global_constant_draw_multiplier_postmatch_ceiling_hits": best,
        "ceiling_draw_counts": [
            {"draw_predictions": a, "draw_hits": b, "draw_false_positives": c}
            for a, b, c in sorted(best_counts)],
        "additional_hits_needed_beyond_constant_multiplier_for168": max(0, 168 - best),
        "conditional_direction_correct_nondraw": conditional_correct,
        "unrestricted_label_aware_draw_selector_bound_hits": unrestricted,
        "unique_boundary_groups": len(levels),
        "exact_boundary_tie_groups": sum(
            sum(item["threshold"] == level for item in items) > 1 for level in levels),
        "independent_exact_probability_decision_checks": brute_checks,
        "curve_without_deployable_multipliers": curve,
    }


def main(replace_unverified=False):
    receipt_path = WORK / "change_direction_draw_multiplier_ceiling_readback_2026-11-01.json"
    assert not receipt_path.exists()
    if replace_unverified:
        assert OUTPUT.exists() and REPORT.exists()
        assert load(OUTPUT)["status"] == "PASS_EXACT_DESCRIPTIVE_UPPER_BOUND_NOT_A_MODEL"
    else:
        assert not OUTPUT.exists() and not REPORT.exists()
    parent_path = WORK / "change_direction_round150_report_readback_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_REPORT_AND_FINAL_SOURCE_READBACK"
    assert parent["full_target_denominator"] == 258
    source_hashes = dict(parent["source_hashes"])
    for path in (parent_path, Path(__file__).resolve()):
        source_hashes[str(path)] = digest(path)
    hashes_readback(source_hashes)
    prediction_path = WORK / "change_direction_round150_2026-11-01/predictions.json"
    assert source_hashes[str(prediction_path)] == digest(prediction_path)
    rows = load(prediction_path)
    assert len(rows) == len({row["id"] for row in rows}) == 258
    assert len({row["date"] for row in rows}) == 31
    assert Counter(row["label"] for row in rows) == {0: 118, 1: 63, 2: 77}
    names = ["market", "round94_best"] + [
        f"market_rank150_{design}_depth{depth}{suffix}"
        for design in ("compact", "expanded") for depth in (1, 2)
        for suffix in ("", "_market25", "_round94_25")]
    detail = {name: ceiling(rows, name) for name in names}
    hashes_readback(source_hashes)
    payload = {
        "status": "PASS_EXACT_DESCRIPTIVE_UPPER_BOUND_NOT_A_MODEL",
        "full_target_denominator": 258,
        "actual_class_counts": {
            str(k): v for k, v in Counter(row["label"] for row in rows).items()},
        "fixed_models": names, "detail": detail,
        "uses_postmatch_target_labels": True,
        "no_parameter_or_model_selected_for_deployment": True,
        "no_real_fit": True, "no_predictions_modified": True,
        "production_activation": False, "source_hashes": source_hashes,
    }
    text = [
        "# 统一平局权重能否补足命中缺口：精确描述性上界",
        "",
        "使用第150轮已完成独立核验的完整258场三盘队列，实际主/平/客为118/63/77。"
        "固定纳入盘口、round94_best及第150轮全部12个新增方案。原始模型不重新训练或修改。",
        "",
        "对每个固定模型保持主客概率比例，只允许所有比赛共用一个正的平局倍率。"
        "精确枚举每个排序边界之前、边界处、之后的全部分类状态，包含主/平/客既有优先顺序的并列规则。"
        "每个状态由独立的有理数概率乘法再次核对。",
        "",
        "**上界使用全部赛后标签寻找最大值，是不可部署的回看上界，不能算作研究模型命中率或达标。**"
        "不输出倍率数值，不用目标标签选择下一轮参数，也不拼接联赛赢家。"
        "若连此上界仍不足168场，说明该固定模型仅靠统一平局倍率不能达到目标；"
        "这不排除改变逐场排序或主客方向后取得改善。",
        "",
        "| 固定模型 | 原始命中/258 | 统一倍率回看上界/258 | 上界仍差168 | 上界平局预测/命中/误报 |",
        "|---|---:|---:|---:|---|",
    ]
    for name, record in detail.items():
        draw = "; ".join(
            f"{r['draw_predictions']}/{r['draw_hits']}/{r['draw_false_positives']}"
            for r in record["ceiling_draw_counts"])
        text.append(
            f"| {name} | {record['ordinary']['hits']} | "
            f"{record['global_constant_draw_multiplier_postmatch_ceiling_hits']} | "
            f"{record['additional_hits_needed_beyond_constant_multiplier_for168']} | {draw} |")
    checks = sum(r["independent_exact_probability_decision_checks"] for r in detail.values())
    text.extend([
        "",
        f"完整14个固定模型，共{checks}次逐场精确分类复核；"
        f"{len(source_hashes)}项冻结来源复读一致。JSON保留全部状态的聚合计数。",
        "",
        "风险：此上界专门利用赛后标签，任何上界改善均不代表可实现的赛前增益。"
        "原始队列重复研究的选择偏差仍未校正，没有未触碰留出集。"
        "第151、152轮既定预注册及冻结来源保持原版本。",
    ])
    save(OUTPUT, payload)
    REPORT.write_text("\n".join(text) + "\n")
    assert load(OUTPUT) == payload
    for name, record in detail.items():
        assert name in REPORT.read_text()
        assert record["denominator"] == 258
    save(receipt_path, {
        "status": "PASS_JSON_AND_REPORT_READBACK",
        "full_target_denominator": 258,
        "exact_probability_decision_checks": checks,
        "source_hashes": {
            **source_hashes, str(OUTPUT): digest(OUTPUT), str(REPORT): digest(REPORT)},
        "repair_note": "JSON class-count keys normalized to strings; numerical method unchanged."
        if replace_unverified else None,
        "no_predictions_modified": True, "production_activation": False,
    })
    print("DRAW_CEILING_PASS", checks, len(source_hashes), flush=True)
    for name, record in detail.items():
        print(name, record["ordinary"]["hits"],
              record["global_constant_draw_multiplier_postmatch_ceiling_hits"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replace-unverified", action="store_true")
    main(parser.parse_args().replace_unverified)
