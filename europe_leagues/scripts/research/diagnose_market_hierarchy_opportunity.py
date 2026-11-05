"""两级概率损失与排序机会诊断；描述性、无训练、无规则选择。"""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback


def components(rows, name):
    draw_losses, conditional_losses, total = [], [], []
    confusion = [[0]*3 for _ in range(3)]
    wrong_nondraw_direction = correct_nondraw_direction_but_draw_selected = wrong_draw_choice = 0
    for r in rows:
        p, y = r["arms"][name], r["label"]
        assert all(a > 0 and math.isfinite(a) for a in p) and abs(math.fsum(p)-1) < 1e-10
        draw = -math.log(p[1] if y == 1 else 1-p[1])
        conditional = 0. if y == 1 else -math.log(p[y]/(1-p[1]))
        nll = -math.log(p[y])
        assert abs(nll-draw-conditional) < 1e-10
        draw_losses.append(draw)
        conditional_losses.append(conditional)
        total.append(nll)
        choice = max(range(3), key=lambda c: p[c])
        confusion[y][choice] += 1
        direction = max((0, 2), key=lambda c: p[c])
        if y != 1:
            wrong_nondraw_direction += direction != y
            correct_nondraw_direction_but_draw_selected += direction == y and choice == 1
        else:
            wrong_draw_choice += choice != 1
    n = len(rows)
    hits = sum(confusion[c][c] for c in range(3))
    # Error categories partition all mistakes, independent of any fitted rule.
    direction_errors = sum(1 for r in rows if r["label"] != 1 and
        max(range(3), key=lambda c: r["arms"][name][c]) != r["label"] and
        max((0, 2), key=lambda c: r["arms"][name][c]) != r["label"])
    assert n-hits == direction_errors+correct_nondraw_direction_but_draw_selected+wrong_draw_choice
    return {"samples": n, "hits": hits, "confusion_actual_rows": confusion,
        "draw_binary_nll": math.fsum(draw_losses)/n,
        "conditional_nll_per_all_target": math.fsum(conditional_losses)/n,
        "three_class_nll": math.fsum(total)/n,
        "wrong_nondraw_conditional_direction": wrong_nondraw_direction,
        "mistake_wrong_conditional_direction": direction_errors,
        "mistake_correct_nondraw_direction_but_draw_selected": correct_nondraw_direction_but_draw_selected,
        "mistake_actual_draw_not_selected": wrong_draw_choice}


def execute():
    output = WORK/"change_direction_round147_two_head_diagnostic_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    predictions = WORK/"change_direction_round147_2026-11-01/predictions.json"
    summary_path = predictions.parent/"summary.json"
    rows, summary = load(predictions), load(summary_path)
    assert len(rows) == len({r["id"] for r in rows}) == 258
    # Fixed baselines plus every preregistered pure147 model; no best-target selection.
    names = ["market", "round94_best"]+[
        n for n in summary["overall"] if n.startswith("market_draw147_") and
        not n.endswith(("_market25", "_round94_25"))]
    result = {"overall": {"all": {n: components(rows, n) for n in names}}, "by_league": {}}
    for league in sorted({r["league"] for r in rows}):
        result["by_league"][league] = {
            n: components([r for r in rows if r["league"] == league], n) for n in names}
    for name in names:
        q = result["overall"]["all"][name]
        assert q["hits"] == summary["overall"][name]["hits"]
        assert round(q["three_class_nll"], 6) == summary["overall"][name]["nll"]
        if name.startswith("market_draw147_"):
            assert q["draw_binary_nll"] == result["overall"]["all"]["market"]["draw_binary_nll"]
    hashes = {str(p): digest(p) for p in (predictions, summary_path, Path(__file__).resolve())}
    hashes_readback(hashes)
    lines = ["# 第147轮两级损失与错误分解", "",
        "描述性赛后诊断，不用于选择模型或拼接目标赢家。三类NLL严格分解为"
        "平局二元损失与非平局条件主客损失；完整258场及五联赛分母。",
        "第148轮已在本诊断前预注册；本诊断不修改其策略。", "",
        "| 分组 | 方案 | 分母 | 命中 | 平局NLL | 条件主客NLL/全部场 | 条件方向错导致错判 | 方向对但选平 | 真平未选平 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for scope in result.values():
        for group, models in scope.items():
            for name, q in models.items():
                lines.append(f"| {group} | {name} | {q['samples']} | {q['hits']} | "
                    f"{q['draw_binary_nll']:.6f} | {q['conditional_nll_per_all_target']:.6f} | "
                    f"{q['mistake_wrong_conditional_direction']} | "
                    f"{q['mistake_correct_nondraw_direction_but_draw_selected']} | "
                    f"{q['mistake_actual_draw_not_selected']} |")
    save(output, {"status": "PASS_DESCRIPTIVE_TRAINING_OUTPUT_DIAGNOSTIC",
        "round147_final_audit_claimed": False, "full_target_denominator": 258,
        "fitted_or_selected_rules": False, "production_activation": False,
        "loss_factorization_checks": len(rows)*len(names), "results": result, "source_hashes": hashes})
    report.write_text("\n".join(lines)+"\n")
    assert len([s for s in report.read_text().splitlines() if s.startswith("|")]) == 38
    print("HIERARCHY_DIAGNOSTIC_PASS", len(rows)*len(names), flush=True)
    for name, q in result["overall"]["all"].items():
        print(name, q, flush=True)


if __name__ == "__main__":
    execute()
