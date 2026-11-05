"""第154轮真实字段/监督资格预检；独立重建88窗口，不拟合真实模型。"""
from collections import Counter
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_geometry_tree import independent_vectors


def execute():
    output = WORK / "change_direction_round154_eligibility_2026-11-01.json"
    assert not output.exists()
    parent_path = WORK / "change_direction_round153_eligibility_2026-11-01.json"
    prereg = WORK / "change_direction_round154_preregistration_2026-11-01.md"
    feature_path = WORK / "change_direction_round139_2026-11-01/features.json"
    target_path = WORK / "change_direction_round152_2026-11-01/predictions.json"
    parent, pool, targets = (load(path) for path in (parent_path, feature_path, target_path))
    assert parent["status"] == "PASS_GEOMETRY_IDENTITY_ELIGIBILITY_NO_FIT"
    hashes = dict(parent["source_hashes"])
    for path in (parent_path, prereg, feature_path, target_path, Path(__file__).resolve(),
                 ROOT / "scripts/research/research_market_separate_core.py"):
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    fi, ri = {r["id"]: r for r in pool}, {r["id"]: r for r in targets}
    assert len(pool) == len(fi) == 1433 and len(targets) == len(ri) == 258
    vector_checks = 0
    for row in pool:
        for design in ("compact", "expanded"):
            independent_vectors(row, design)
            vector_checks += 2
    folds, checks, cache_keys = [], 0, set()
    difference = []
    for old in parent["folds"]:
        day, league, season = old["date"], old["league"], old["target_season"]
        assert all(ri[key]["date"] == day and ri[key]["league"] == league
                   and fi[key]["season"] == season for key in old["target_ids"])
        assert all(fi[key][field] == ri[key][field] for key in old["target_ids"]
                   for field in ("date", "league", "goals", "label", "home", "away"))
        past = [r for r in pool if r["date"] < day and r["league"] == league]
        current = sorted((r for r in past if r["season"] == season),
                         key=lambda r: (r["date"], r["id"]))
        days = sorted({r["date"] for r in current})
        boundary = days[3*len(days)//4] if len(days) >= 3 else None
        selection = [r for r in current if boundary and r["date"] < boundary]
        calibration = [r for r in current if boundary and r["date"] >= boundary]
        conditional = [r for r in selection if r["label"] != 1]
        assert not {r["date"] for r in selection} & {r["date"] for r in calibration}
        if days:
            assert all(r["season"] == season for r in past if r["date"] >= days[0])
        reasons = (["current_history_fewer_than3_days"] if len(days) < 3 else [])+(
            ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
            ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])+(
            ["selection_no_non_draw_supervision"] if not conditional else [])
        histories = []
        if not reasons:
            for prior_day in days:
                prior = [r for r in past if r["date"] < prior_day]
                daily = [r for r in current if r["date"] == prior_day]
                assert all(r["date"] < prior_day < day for r in prior)
                rr = (["fewer_than30_rows"] if len(prior) < 30 else [])+(
                    ["missing_class"] if {r["label"] for r in prior} != {0, 1, 2} else [])
                histories.append({"date": prior_day, "training_ids": [r["id"] for r in prior],
                                  "target_ids": [r["id"] for r in daily], "reasons": rr})
                cache_keys.add((league, season, prior_day))
                checks += len(prior)+len(daily)
            reasons = ["oof_history_fit_ineligible:"+h["date"] for h in histories if h["reasons"]]
        fold = {
            "date": day, "league": league, "target_season": season, "target_ids": old["target_ids"],
            "training_ids": [r["id"] for r in past], "boundary": boundary,
            "selection_ids": [r["id"] for r in selection],
            "calibration_ids": [r["id"] for r in calibration],
            "selection_supervision_ids": [[r["id"] for r in selection], [r["id"] for r in conditional]],
            "learned": not reasons, "cold_start_reasons": reasons, "oof_history": histories}
        assert all(fold[key] == old[key] for key in (
            "date", "league", "target_season", "target_ids", "training_ids",
            "boundary", "selection_ids", "calibration_ids"))
        if any(fold[key] != old[key] for key in ("learned", "cold_start_reasons", "oof_history")):
            difference.append({"date": day, "league": league, "before": old["cold_start_reasons"],
                               "after": reasons})
        folds.append(fold)
        checks += len(past)
    learned = [f for f in folds if f["learned"]]
    cold_ids = [key for f in folds if not f["learned"] for key in f["target_ids"]]
    assert len(folds) == 88 and Counter(key for f in folds for key in f["target_ids"]) == Counter(ri.keys())
    assert vector_checks == 5732
    ranges = {}
    for segment in ("selection", "calibration"):
        sizes = [len(f[segment+"_ids"]) for f in learned]
        ranges[segment] = [min(sizes), statistics.median(sizes), max(sizes)] if sizes else []
    supervision_ranges = {}
    for head in (0, 1):
        sizes = [len(f["selection_supervision_ids"][head]) for f in learned]
        supervision_ranges[str(head)] = [min(sizes), statistics.median(sizes), max(sizes)] if sizes else []
    hashes_readback(hashes)
    save(output, {
        "status": "PASS_SEPARATE_HEAD_IDENTITY_ELIGIBILITY_NO_FIT", "no_real_model_fit": True,
        "full_target_denominator": 258, "folds": folds, "vector_checks": vector_checks,
        "history_identity_checks": checks, "learned_folds_per_scheme": len(learned),
        "cold_folds_per_scheme": 88-len(learned), "cold_target_ids_per_scheme": cold_ids,
        "learned_targets_per_scheme": 258-len(cold_ids), "validation_rows": ranges,
        "head_selection_supervision_rows": supervision_ranges,
        "unique_oof_dates_per_scheme": len(cache_keys), "parent_qualification_differences": difference,
        "source_hashes": hashes, "production_activation": False})
    print("ELIGIBILITY154_PASS", vector_checks, checks, len(learned), len(cold_ids),
          len(cache_keys), supervision_ranges, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
