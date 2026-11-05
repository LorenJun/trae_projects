"""第147轮数学可达性诊断；使用旧冻结队列，不训练、不选择模型。"""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback


def diagnose(rows):
    unreachable = []
    witnesses = []
    for row in rows:
        d, y = row["arms"]["market"][1], row["label"]
        # Open simplex: both conditional home/away components must be positive.
        reachable = d < .5 if y != 1 else d > 1/3
        if reachable:
            if y == 1:
                p = [(1-d)/2, d, (1-d)/2]
            else:
                other = min((1-d)/4, (1-2*d)/2)
                assert other > 0
                p = [1-d-other, d, other]
                if y == 2:
                    p = [other, d, 1-d-other]
            assert all(v > 0 for v in p) and abs(math.fsum(p)-1) < 1e-12
            assert p[1] == d and max(range(3), key=lambda c: p[c]) == y
            witnesses.append(row["id"])
        else:
            if y == 1:
                assert max((1-d)/2, (1-d)/2) >= d
            else:
                assert 1-d <= d
            unreachable.append({"id": row["id"], "label": y, "market_draw": d})
    return {"samples": len(rows), "reachable_label_count_upper_bound": len(witnesses),
            "unreachable_labels": unreachable, "reachable_witness_ids": witnesses,
            "market_draw_above_one_third": sum(r["arms"]["market"][1] > 1/3 for r in rows),
            "market_draw_at_least_half": sum(r["arms"]["market"][1] >= .5 for r in rows),
            "actual_draws": sum(r["label"] == 1 for r in rows)}


def execute():
    out = WORK/"change_direction_round147_anchor_feasibility_2026-11-01.json"
    report = WORK/"change_direction_round147_anchor_feasibility_2026-11-01.md"
    assert not out.exists() and not report.exists()
    path = WORK/"change_direction_round145_2026-11-01/predictions.json"
    rows = load(path)
    assert len(rows) == len({r["id"] for r in rows}) == 258
    results = {"overall": diagnose(rows), "by_league": {
        l: diagnose([r for r in rows if r["league"] == l]) for l in sorted({r["league"] for r in rows})}}
    total = results["overall"]
    assert total["reachable_label_count_upper_bound"]+len(total["unreachable_labels"]) == 258
    assert sum(v["samples"] for v in results["by_league"].values()) == 258
    lines = ["# 第147轮盘口平局概率固定后的数学可达性", "",
        "仅使用已冻结第145轮完整队列；这是事后数学上界，不是可实现的模型成绩，"
        "不用于选轮、调权、删样或改动第147轮预注册。",
        "固定pD、H+A=1-pD且H/A严格为正时：平局成为严格Top1需要pD>1/3；"
        "主胜或客胜成为Top1需要pD<1/2。不可达标签仍保留在258场分母中。",
        "", "| 范围 | 分母 | 实际平局 | pD>1/3 | pD≥1/2 | 不可达标签 | 数学上界 |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for name, group in [("overall", total), *results["by_league"].items()]:
        lines.append(f"| {name} | {group['samples']} | {group['actual_draws']} | "
                     f"{group['market_draw_above_one_third']} | {group['market_draw_at_least_half']} | "
                     f"{len(group['unreachable_labels'])} | {group['reachable_label_count_upper_bound']} |")
    lines += ["", "使用标签构造的可达见证只能证明概率空间存在该方向，"
              "不能证明趋势模型知道正确方向；该上界不能用于宣称达标。"
              "round94固定融合不受本轮纯模型恒等式约束，本上界不适用于它。", ""]
    hashes = {str(path): digest(path), str(Path(__file__).resolve()): digest(Path(__file__).resolve())}
    hashes_readback(hashes)
    report.write_text("\n".join(lines))
    hashes[str(report)] = digest(report)
    save(out, {"status": "PASS_DESCRIPTIVE_MATHEMATICAL_BOUND_ONLY", "results": results,
               "source_hashes": hashes, "new_model_fit": False, "selection_used": False,
               "production_activation": False})
    print("ANCHOR_FEASIBILITY_PASS", total["samples"], total["reachable_label_count_upper_bound"],
          "unreachable", len(total["unreachable_labels"]), flush=True)


if __name__ == "__main__":
    execute()
