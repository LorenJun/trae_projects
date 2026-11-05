"""Attribute independently verified expansion results without fitting or selecting."""
import argparse
import json
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research.research_joint_hit_diagnosis import compare, stats
from scripts.research.research_joint_top1_utility import read, save, digest

FAMILIES = {
    "ordered": "joint_ordered_residual_2026-11-02",
    "native": "joint_native_expansion_2026-11-02",
    "history": "joint_history_expansion_2026-11-02",
    "hierarchical": "joint_hierarchical_history_2026-11-02",
}


def run(work, family):
    out = work/FAMILIES[family]
    verified = read(out/"independent_verification.json")
    assert verified["status"].startswith("PASS_")
    paths = [out/n for n in ("predictions.json", "folds.json", "summary.json",
                             "independent_verification.json")]
    hashes = {str(p): digest(p) for p in paths}
    rows = read(paths[0])
    folds = read(paths[1])
    reference = read(work/"complete_chain_oof_2026-11-01/oof.json")
    ref = {r["id"]: r for r in reference}
    assert len(rows) == len({r["id"] for r in rows}) == len(ref) == 1433
    assert {r["id"] for r in rows} == set(ref)
    for r in rows:
        for k in ("date", "league", "season", "label", "reference_target",
                  "market_fields_complete"):
            assert r[k] == ref[r["id"]][k]
        assert r["arms"]["complete_chain"] == ref[r["id"]]["arms"]["complete_chain"]
    target = [r for r in rows if r["reference_target"]]
    assert len(target) == 258
    names = list(target[0]["arms"])
    for n in names:
        measured = stats(target, n)
        old = verified["metrics"][n]
        assert measured["hits"] == old["hits"]
        assert abs(measured["nll"]-old["nll"]) < 1e-12
        assert abs(measured["brier"]-old["brier"]) < 1e-12
    fi = {(f["date"], f["league"]): f for f in folds}
    index = {r["id"]: r for r in rows}
    active = []
    for day, league in sorted({(r["date"], r["league"]) for r in target}):
        today = [r for r in target if r["date"] == day and r["league"] == league]
        choice = today[0]["choice"]
        if choice == "complete_chain":
            continue
        selection = fi[day, league]["selection"]
        assert choice in selection["qualified"]
        prior = [index[rid] for rid in selection["ids"]]
        assert all(r["date"] < day and r["league"] == league for r in prior)
        base, model = stats(prior, "complete_chain"), stats(prior, choice)
        active.append({"date": day, "league": league, "choice": choice,
                       "prior_n": len(prior), "prior_gain": model["hits"]-base["hits"],
                       "prior_seasons": dict(Counter(r["season"] for r in prior)),
                       "future": compare(today, "selected")})
    common = [r for r in target if all(
        max(range(3), key=lambda k: r["arms"][n][k]) != r["label"] for n in names)]
    evidence = {
        "scope": "observed_historical_research_diagnostic",
        "family": family, "production_activation": False, "denominator": 258,
        "required_hits": 168, "source_hashes": hashes,
        "derived_market_fields_complete": sum(r["market_fields_complete"] for r in target),
        "derived_market_fields_incomplete_ids": [
            r["id"] for r in target if not r["market_fields_complete"]],
        "complete_derived_fields_diagnostic": {
            n: stats([r for r in target if r["market_fields_complete"]], n) for n in names},
        "current": {n: compare(target, n) for n in names},
        "league": {l: {n: stats([r for r in target if r["league"] == l], n)
                       for n in names} for l in sorted({r["league"] for r in target})},
        "season_fitted": {s: {n: stats(
            [r for r in rows if r["season"] == s and r["fitted"]], n) for n in names}
            for s in sorted({r["season"] for r in rows})},
        "selection_choices": dict(Counter(r["choice"] for r in target)),
        "active_selection_folds": active,
        "all_arms_missed": {"n": len(common),
                            "actual_counts": dict(Counter(r["label"] for r in common)),
                            "ids": [r["id"] for r in common]},
        "oracle_coverage_diagnostic_only": 258-len(common),
    }
    assert hashes == {str(p): digest(p) for p in paths}
    save(out/"hit_diagnosis.json", evidence)
    lines = ["# 独立核验后的命中变化归因", "",
             "固定258场历史研究。此诊断不训练、不择优上线；按联赛展示只用于归因。"
             "其中256场市场衍生字段有限、2场让球数值解析缺口；该标记不等同于真实三盘质量门。"
             "完整衍生字段子集仅作为诊断，主分母保持258。",
             "", "|候选|命中|新增/丢失|主/平/客命中|NLL|Brier|",
             "|---|---:|---|---|---:|---:|"]
    for n in names:
        m = evidence["current"][n]
        c, groups = m["candidate"], m["groups"]
        lines.append(f"|{n}|{c['hits']}/258|{groups.get('gain', {}).get('n', 0)}/"
                     f"{groups.get('loss', {}).get('n', 0)}|{c['class_hits']}|"
                     f"{c['nll']:.6f}|{c['brier']:.6f}|")
    lines += ["", f"全部候选共同漏判{len(common)}场，结果分布"
              f"{evidence['all_arms_missed']['actual_counts']}（0主、1平、2客）。"
              "事后联合覆盖仅用于衡量候选是否带来互补信息，不代表可部署准确率。",
              "", f"前序选择器启用分布：{evidence['selection_choices']}。",
              "此前窗口收益、当日收益、改判逐场概率和旧新季迁移见"
              "[完整归因](hit_diagnosis.json)。"]
    (out/"hit_diagnosis.md").write_text("\n".join(lines)+"\n")
    print(json.dumps({"family": family, "hits": {
        n: evidence["current"][n]["candidate"]["hits"] for n in names},
        "common_missed": len(common)}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--family", choices=FAMILIES, required=True)
    args = parser.parse_args()
    run(args.work.resolve(), args.family)
