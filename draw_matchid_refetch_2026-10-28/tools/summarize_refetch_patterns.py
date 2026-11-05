"""Describe fresh historical quote differences without fitting on postmatch data."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median

from compare_draw_matchid_refresh import ROOT
from validate_draw_pressure import paired_features

NAMES = dict(zip(("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1"),
                 ("英超", "西甲", "意甲", "德甲", "法甲")))
KEYS = ("market_draw_logit", "market_gap", "total_line", "paired_draw_change",
        "paired_balance_change", "draw_cut_fraction", "favorite_water_change",
        "under_support_change")


def safe_features(snapshot):
    try:
        return paired_features(snapshot)[0]
    except (ValueError, TypeError, KeyError, ZeroDivisionError):
        return {}


def low_balanced(values):
    total, gap = values.get("total_line"), values.get("market_gap")
    return None if total is None or gap is None else total <= 2.5 and gap <= .15


def summarize(values):
    valid = [v for v in values if v is not None]
    return {"n": len(valid), "median": median(valid) if valid else None,
            "positive": sum(v > 1e-8 for v in valid),
            "negative": sum(v < -1e-8 for v in valid)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    folder = args.output
    manifest = json.loads((folder/"fetch_manifest.json").read_text())
    compare = json.loads((folder/"refetch_comparison.json").read_text())
    details = json.loads((folder/"company_differences.json").read_text())
    with gzip.open(args.inputs, "rt") as stream:
        jobs = {str(j["record"]["external_match_id"]): j for j in json.load(stream)["jobs"]}
    by_match = {}
    for row in details:
        by_match.setdefault(str(row["match_id"]), []).append(row)
    cases = []
    for item in manifest["matches"]:
        if not item.get("path") or item["status"] != "complete":
            continue
        path = Path(item["path"])
        if not path.is_absolute():
            path = ROOT/path
        new = json.loads(path.read_text())
        record = item["record"]
        mid = str(record["external_match_id"])
        old_values = safe_features(jobs[mid]["after"])
        new_values = safe_features(new)
        rows = by_match.get(mid, [])
        final = [r for r in rows if r["market"] == "欧赔" and r["phase"] == "final"
                 and r["comparable"]]
        movements = []
        euro_rows = {r["company"]: {} for r in rows if r["market"] == "欧赔"}
        for r in rows:
            if r["market"] == "欧赔":
                euro_rows[r["company"]][r["phase"]] = r
        for company, phases in euro_rows.items():
            if not all(k in phases for k in ("initial", "final")):
                continue
            before = phases["final"]["original"]["draw"]-phases["initial"]["original"]["draw"]
            after = phases["final"]["refetch"]["draw"]-phases["initial"]["refetch"]["draw"]
            sign = lambda v: 1 if v > 1e-8 else -1 if v < -1e-8 else 0
            movements.append({"company": company, "old_draw_odds_movement": before,
                              "new_draw_odds_movement": after,
                              "direction_preserved": sign(before) == sign(after)})
        cases.append({
            "record": record, "independent_identity_verified": item["independent_identity_verified"],
            "old_features": old_values, "new_features": new_values,
            "old_low_balanced": low_balanced(old_values),
            "new_low_balanced": low_balanced(new_values),
            "paired_final_draw_probability_delta": summarize(
                [r["draw_probability_delta"] for r in final]),
            "paired_final_draw_odds_delta": summarize([r["deltas"]["draw"] for r in final]),
            "company_draw_movement": movements,
            "company_phase_n": len(rows),
            "changed_company_phase_n": sum(r["changed"] for r in rows),
            "training_eligible": False,
        })
    stats = {}
    for league in NAMES:
        selected = [c for c in cases if c["record"]["league"] == league]
        feature_stats = {}
        for key in KEYS:
            pairs = [(c["old_features"].get(key), c["new_features"].get(key)) for c in selected]
            feature_stats[key] = {
                "original": summarize([a for a, b in pairs]),
                "refetch": summarize([b for a, b in pairs]),
                "delta": summarize([b-a for a, b in pairs if a is not None and b is not None])}
        movements = [r for c in selected for r in c["company_draw_movement"]]
        stats[league] = {
            "n": len(selected), "features": feature_stats,
            "old_low_balanced_n": sum(c["old_low_balanced"] is True for c in selected),
            "new_low_balanced_n": sum(c["new_low_balanced"] is True for c in selected),
            "low_balanced_changed_n": sum(c["old_low_balanced"] is not None
                and c["new_low_balanced"] is not None
                and c["old_low_balanced"] != c["new_low_balanced"] for c in selected),
            "paired_final_draw_probability_delta": summarize(
                [c["paired_final_draw_probability_delta"]["median"] for c in selected]),
            "movement_company_n": len(movements),
            "movement_direction_preserved_n": sum(r["direction_preserved"] for r in movements)}
    payload = {"fetch_counts": manifest["counts"], "complete_compared_n": len(cases),
               "independent_identity_verified_n": sum(c["independent_identity_verified"] for c in cases),
               "refetched_non_draw_control_n": 0, "by_league": stats, "cases": cases,
               "original_sources_unchanged": manifest["original_sources_unchanged"],
               "prematch_training_eligible": False,
               "interpretation": "Descriptive postmatch differences; selection on draws cannot establish specificity"}
    (folder/"refetch_patterns.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    lines = ["# MatchID重抓的同公司证据卡", "",
             "仅描述赛后历史页面与原快照的差异。当前没有重抓非平局对照，"
             "不能据此计算平局识别准确率；未认证页面身份的场次仍需独立核验。", "",
             "| 联赛 | 完整重抓 | 低总球均衡：旧/新 | 条件变化 | 平赔走势方向保留：公司数 |",
             "|---|---:|---:|---:|---:|"]
    for league, name in NAMES.items():
        s = stats[league]
        lines.append(f"| {name} | {s['n']} | {s['old_low_balanced_n']}/{s['new_low_balanced_n']} | "
                     f"{s['low_balanced_changed_n']} | "
                     f"{s['movement_direction_preserved_n']}/{s['movement_company_n']} |")
    for league, name in NAMES.items():
        selected = sorted([c for c in cases if c["record"]["league"] == league],
                          key=lambda c: c["changed_company_phase_n"], reverse=True)[:3]
        for case in selected:
            r = case["record"]
            mid = str(r["external_match_id"])
            lines += ["", f"## {name}：{r['home']} {r['actual']} {r['away']}（{mid}）", "",
                      f"比赛日期：{r['date']}；身份独立核验：{case['independent_identity_verified']}。"
                      f"同公司阶段报价{case['company_phase_n']}条，改变{case['changed_company_phase_n']}条。",
                      "", "| 公司 | 阶段 | 原平赔 | 新平赔 | 差值 |",
                      "|---|---|---:|---:|---:|"]
            euro = [row for row in by_match.get(mid, []) if row["market"] == "欧赔"]
            euro.sort(key=lambda row: abs(row["deltas"]["draw"]), reverse=True)
            for row in euro[:8]:
                lines.append(f"| {row['company']} | {row['phase']} | "
                             f"{row['original']['draw']:.3f} | {row['refetch']['draw']:.3f} | "
                             f"{row['deltas']['draw']:+.3f} |")
            lines += ["", "| 特征 | 原快照 | 新返回 |", "|---|---:|---:|"]
            for key in KEYS:
                fmt = lambda value: "缺失" if value is None else f"{value:.5f}"
                lines.append(f"| {key} | {fmt(case['old_features'].get(key))} | "
                             f"{fmt(case['new_features'].get(key))} |")
    (folder/"refetch_case_cards.md").write_text("\n".join(lines)+"\n")
    print(json.dumps({"complete_compared_n": len(cases), "counts": manifest["counts"],
                      "independent_identity_verified_n": payload["independent_identity_verified_n"]}))


if __name__ == "__main__":
    main()
