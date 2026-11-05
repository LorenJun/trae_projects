"""第155轮最近20历史比赛日资格预检；只核对真实字段/身份，不拟合。"""
from collections import Counter
from datetime import date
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
    output = WORK / "change_direction_round155_eligibility_2026-11-01.json"
    assert not output.exists()
    parent_path = WORK / "change_direction_round154_eligibility_2026-11-01.json"
    prereg = WORK / "change_direction_round155_preregistration_2026-11-01.md"
    feature_path = WORK / "change_direction_round139_2026-11-01/features.json"
    target_path = WORK / "change_direction_round152_2026-11-01/predictions.json"
    parent, pool, targets = (load(path) for path in (parent_path, feature_path, target_path))
    assert parent["status"] == "PASS_SEPARATE_HEAD_IDENTITY_ELIGIBILITY_NO_FIT"
    hashes = dict(parent["source_hashes"])
    for path in (parent_path, prereg, feature_path, target_path, Path(__file__).resolve()):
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
    changes = []
    for old in parent["folds"]:
        day, league, season = old["date"], old["league"], old["target_season"]
        assert all(ri[key]["date"] == day and ri[key]["league"] == league
                   and fi[key]["season"] == season for key in old["target_ids"])
        assert all(fi[key][field] == ri[key][field] for key in old["target_ids"]
                   for field in ("date", "league", "goals", "label", "home", "away"))
        past = [r for r in pool if r["date"] < day and r["league"] == league]
        days = sorted({r["date"] for r in past})[-20:]
        selected = sorted((r for r in past if r["date"] in days), key=lambda r: (r["date"], r["id"]))
        boundary = days[3*len(days)//4] if len(days) >= 3 else None
        selection = [r for r in selected if boundary and r["date"] < boundary]
        calibration = [r for r in selected if boundary and r["date"] >= boundary]
        conditional = [r for r in selection if r["label"] != 1]
        assert not {r["date"] for r in selection} & {r["date"] for r in calibration}
        reasons = (["recent_history_fewer_than3_days"] if len(days) < 3 else [])+(
            ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
            ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])+(
            ["selection_no_non_draw_supervision"] if not conditional else [])
        histories = []
        if not reasons:
            for prior_day in days:
                prior = [r for r in past if r["date"] < prior_day]
                daily = [r for r in selected if r["date"] == prior_day]
                daily_seasons = {r["season"] for r in daily}
                assert len(daily_seasons) == 1
                daily_season = next(iter(daily_seasons))
                assert all(r["date"] < prior_day < day for r in prior)
                rr = (["fewer_than30_rows"] if len(prior) < 30 else [])+(
                    ["missing_class"] if {r["label"] for r in prior} != {0, 1, 2} else [])
                histories.append({
                    "date": prior_day, "season": daily_season, "training_ids": [r["id"] for r in prior],
                    "target_ids": [r["id"] for r in daily], "reasons": rr})
                cache_keys.add((league, daily_season, prior_day))
                checks += len(prior)+len(daily)
            reasons = ["oof_history_fit_ineligible:"+h["date"] for h in histories if h["reasons"]]
        segment_counts = {}
        for key, rows in (("selection", selection), ("calibration", calibration),
                          ("conditional_selection", conditional)):
            old_rows = sum(r["season"] == "2025" for r in rows)
            current_rows = sum(r["season"] == "2026" for r in rows)
            assert old_rows+current_rows == len(rows)
            weight = old_rows*.25+current_rows
            segment_counts[key] = {
                "old_rows": old_rows, "current_rows": current_rows, "effective_weight": weight,
                "current_weight_fraction": current_rows/weight if weight else None}
        fold = {
            "date": day, "league": league, "target_season": season, "target_ids": old["target_ids"],
            "training_ids": [r["id"] for r in past], "recent_history_days": days,
            "boundary": boundary, "selection_ids": [r["id"] for r in selection],
            "calibration_ids": [r["id"] for r in calibration],
            "selection_supervision_ids": [[r["id"] for r in selection], [r["id"] for r in conditional]],
            "learned": not reasons, "cold_start_reasons": reasons, "oof_history": histories,
            "segment_season_counts": segment_counts,
            "oldest_selected_day_age_days": (date.fromisoformat(day)-date.fromisoformat(days[0])).days
            if days else None,
            "selected_date_span_days": (date.fromisoformat(days[-1])-date.fromisoformat(days[0])).days
            if days else None}
        if fold["learned"] != old["learned"]:
            changes.append({"date": day, "league": league, "target_ids": old["target_ids"],
                            "before_learned": old["learned"], "after_learned": fold["learned"],
                            "before_reasons": old["cold_start_reasons"], "after_reasons": reasons})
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
    ages = [f["oldest_selected_day_age_days"] for f in learned]
    hashes_readback(hashes)
    save(output, {
        "status": "PASS_RECENT_HISTORY_IDENTITY_ELIGIBILITY_NO_FIT", "no_real_model_fit": True,
        "full_target_denominator": 258, "recent_history_max_days": 20,
        "folds": folds, "vector_checks": vector_checks, "history_identity_checks": checks,
        "learned_folds_per_scheme": len(learned), "cold_folds_per_scheme": 88-len(learned),
        "cold_target_ids_per_scheme": cold_ids, "learned_targets_per_scheme": 258-len(cold_ids),
        "validation_rows": ranges, "unique_oof_dates_per_scheme": len(cache_keys),
        "oldest_day_age_min_median_max": [min(ages), statistics.median(ages), max(ages)] if ages else [],
        "parent_qualification_changes": changes, "source_hashes": hashes, "production_activation": False})
    print("ELIGIBILITY155_PASS", vector_checks, checks, len(learned), len(cold_ids),
          len(cache_keys), ranges, "oldest_day_ages", [min(ages), statistics.median(ages), max(ages)]
          if ages else [], len(hashes), flush=True)


if __name__ == "__main__":
    execute()
