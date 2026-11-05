"""第153轮真实双头字段与完整逐日资格复算；没有真实模型拟合。"""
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
    output = WORK / "change_direction_round153_eligibility_2026-11-01.json"
    assert not output.exists()
    parent_path = WORK / "change_direction_round152_eligibility_2026-11-01.json"
    preflight_path = WORK / "change_direction_round153_model_preflight_2026-11-01.json"
    feature_path = WORK / "change_direction_round139_2026-11-01/features.json"
    target_path = WORK / "change_direction_round151_2026-11-01/predictions.json"
    parent, preflight, pool, targets = (
        load(p) for p in (parent_path, preflight_path, feature_path, target_path))
    assert preflight["status"] == "PASS_GEOMETRY_PREQUENTIAL_MODEL_SYNTHETIC_ONLY"
    assert parent["status"] == "PASS_REAL_IDENTITY_ELIGIBILITY_NO_FIT"
    fi = {r["id"]: r for r in pool}
    ri = {r["id"]: r for r in targets}
    assert len(pool) == len(fi) == 1433 and len(targets) == len(ri) == 258
    vector_checks = 0
    for row in pool:
        for design in ("compact", "expanded"):
            independent_vectors(row, design)
            vector_checks += 2
    folds, checks, cache_keys = [], 0, set()
    for old in parent["folds"]:
        day, league, season = old["date"], old["league"], old["target_season"]
        assert all(ri[key]["date"] == day and ri[key]["league"] == league
                   and fi[key]["season"] == season for key in old["target_ids"])
        assert all(fi[key][field] == ri[key][field] for key in old["target_ids"]
                   for field in ("date", "league", "goals", "label", "home", "away"))
        past = [row for row in pool if row["date"] < day and row["league"] == league]
        current = sorted((row for row in past if row["season"] == season),
                         key=lambda row: (row["date"], row["id"]))
        days = sorted({row["date"] for row in current})
        boundary = days[3*len(days)//4] if len(days) >= 3 else None
        selection = [row for row in current if boundary and row["date"] < boundary]
        calibration = [row for row in current if boundary and row["date"] >= boundary]
        assert not {row["date"] for row in selection} & {row["date"] for row in calibration}
        if days:
            assert all(row["season"] == season for row in past if row["date"] >= days[0])
        reasons = (["current_history_fewer_than3_days"] if len(days) < 3 else [])+(
            ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
            ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])
        histories = []
        if not reasons:
            for prior_day in days:
                prior = [row for row in past if row["date"] < prior_day]
                daily = [row for row in current if row["date"] == prior_day]
                assert all(row["date"] < prior_day < day for row in prior)
                rr = (["fewer_than30_rows"] if len(prior) < 30 else [])+(
                    ["missing_class"] if {row["label"] for row in prior} != {0, 1, 2} else [])
                histories.append({
                    "date": prior_day, "training_ids": [row["id"] for row in prior],
                    "target_ids": [row["id"] for row in daily], "reasons": rr})
                cache_keys.add((league, season, prior_day))
                checks += len(prior)+len(daily)
            reasons = ["oof_history_fit_ineligible:"+r["date"] for r in histories if r["reasons"]]
        fold = {
            "date": day, "league": league, "target_season": season,
            "target_ids": old["target_ids"], "training_ids": [row["id"] for row in past],
            "boundary": boundary, "selection_ids": [row["id"] for row in selection],
            "calibration_ids": [row["id"] for row in calibration],
            "learned": not reasons, "cold_start_reasons": reasons, "oof_history": histories}
        assert fold == old
        folds.append(fold)
        checks += len(past)
    learned = [f for f in folds if f["learned"]]
    cold_ids = [key for f in folds if not f["learned"] for key in f["target_ids"]]
    assert len(folds) == 88 and Counter(key for f in folds for key in f["target_ids"]) == Counter(ri.keys())
    assert len(learned) == 63 and len(cold_ids) == 82 and len(cache_keys) == 83
    ranges = {}
    for segment in ("selection", "calibration"):
        sizes = [len(f[segment+"_ids"]) for f in learned]
        ranges[segment] = [min(sizes), statistics.median(sizes), max(sizes)]
    assert checks == parent["history_identity_checks"] == 226034
    hashes = dict(preflight["source_hashes"])
    for path in (parent_path, preflight_path, feature_path, target_path, Path(__file__).resolve()):
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    save(output, {
        "status": "PASS_GEOMETRY_IDENTITY_ELIGIBILITY_NO_FIT", "no_real_model_fit": True,
        "full_target_denominator": 258, "folds": folds, "vector_checks": vector_checks,
        "history_identity_checks": checks, "learned_folds_per_scheme": len(learned),
        "cold_folds_per_scheme": 88-len(learned), "cold_target_ids_per_scheme": cold_ids,
        "learned_targets_per_scheme": 258-len(cold_ids), "validation_rows": ranges,
        "unique_oof_dates_per_scheme": len(cache_keys), "parent_qualification_exactly_equal": True,
        "source_hashes": hashes})
    print("ELIGIBILITY153_PASS", vector_checks, checks, len(learned),
          len(cold_ids), ranges, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
