"""第152轮真实身份和资格预检；不调用拟合或读取新增目标成绩。"""
from collections import Counter
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_tree_core import vector


def execute():
    output = WORK/"change_direction_round152_eligibility_2026-11-01.json"
    assert not output.exists()
    fp = WORK/"change_direction_round139_2026-11-01/features.json"
    tp = WORK/"change_direction_round149_2026-11-01/predictions.json"
    pool, targets = load(fp), load(tp)
    fi = {r["id"]: r for r in pool}
    assert len(fi) == len(pool) == 1433 and len(targets) == len({r["id"] for r in targets}) == 258
    vectors = 0
    for r in pool:
        v = r["change_features"]
        compact = v[32:60]+v[108:132]+[(v[60]+v[85])/2, (v[84]+v[61])/2,
            (v[64]+v[89])/2, (v[88]+v[65])/2, v[68]+v[92], v[69]+v[93]]
        assert len(compact) == 58 and vector(r, "compact") == compact
        assert len(r["exposure_features"]) == 64 and vector(r, "expanded") == compact+r["exposure_features"]
        vectors += 2
    folds, identity_checks, cache_keys = [], 0, set()
    for day, league in sorted({(r["date"], r["league"]) for r in targets}):
        ts = [r for r in targets if r["date"] == day and r["league"] == league]
        assert all(all(fi[r["id"]][k] == r[k] for k in
                       ("date", "league", "goals", "label", "home", "away")) for r in ts)
        seasons = {fi[r["id"]]["season"] for r in ts}
        assert len(seasons) == 1
        season = next(iter(seasons))
        past = [r for r in pool if r["league"] == league and r["date"] < day]
        current = sorted((r for r in past if r["season"] == season), key=lambda r: (r["date"], r["id"]))
        days = sorted({r["date"] for r in current})
        boundary = days[3*len(days)//4] if len(days) >= 3 else None
        selection = [r for r in current if boundary and r["date"] < boundary]
        calibration = [r for r in current if boundary and r["date"] >= boundary]
        assert all(r["date"] < day and r["league"] == league for r in past)
        if days:
            assert all(r["season"] == season for r in past if r["date"] >= days[0])
        assert not {r["date"] for r in selection} & {r["date"] for r in calibration}
        reasons = (["current_history_fewer_than3_days"] if len(days) < 3 else [])+(
            ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
            ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])
        histories = []
        if not reasons:
            for d in days:
                prior = [r for r in past if r["date"] < d]
                daily = [r for r in current if r["date"] == d]
                assert all(r["date"] < d < day for r in prior)
                rr = (["fewer_than30_rows"] if len(prior) < 30 else [])+(
                    ["missing_class"] if {r["label"] for r in prior} != {0, 1, 2} else [])
                histories.append({"date": d, "training_ids": [r["id"] for r in prior],
                                  "target_ids": [r["id"] for r in daily], "reasons": rr})
                cache_keys.add((league, season, d))
                identity_checks += len(prior)+len(daily)
            reasons = ["oof_history_fit_ineligible:"+r["date"] for r in histories if r["reasons"]]
        identity_checks += len(past)
        folds.append({"date": day, "league": league, "target_season": season,
                      "target_ids": [r["id"] for r in ts], "training_ids": [r["id"] for r in past],
                      "boundary": boundary, "selection_ids": [r["id"] for r in selection],
                      "calibration_ids": [r["id"] for r in calibration],
                      "learned": not reasons, "cold_start_reasons": reasons, "oof_history": histories})
    assert len(folds) == 88 and Counter(k for f in folds for k in f["target_ids"]) == Counter(fi[r["id"]]["id"] for r in targets)
    learned = [f for f in folds if f["learned"]]
    cold_ids = [k for f in folds if not f["learned"] for k in f["target_ids"]]
    ranges = {}
    for name in ("selection", "calibration"):
        counts = [len(f[name+"_ids"]) for f in learned]
        ranges[name] = [min(counts), statistics.median(counts), max(counts)] if counts else []
    preflight_path = WORK/"change_direction_round152_model_preflight_2026-11-01.json"
    preflight = load(preflight_path)
    assert preflight["status"] == "PASS_PREQUENTIAL_MODEL_SYNTHETIC_ONLY"
    hashes = dict(preflight["source_hashes"])
    for path in (fp, tp, preflight_path, Path(__file__).resolve()):
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    receipt = {"status": "PASS_REAL_IDENTITY_ELIGIBILITY_NO_FIT", "no_real_model_fit": True,
               "full_target_denominator": 258, "folds": folds, "vector_checks": vectors,
               "history_identity_checks": identity_checks, "learned_folds_per_scheme": len(learned),
               "cold_folds_per_scheme": 88-len(learned), "cold_target_ids_per_scheme": cold_ids,
               "learned_targets_per_scheme": 258-len(cold_ids), "validation_rows": ranges,
               "unique_oof_dates_per_scheme": len(cache_keys),
               "source_hashes": hashes}
    save(output, receipt)
    print("ELIGIBILITY152_PASS", "learned_folds", len(learned), "cold_targets", len(cold_ids),
          "oof_dates", len(cache_keys), "ranges", ranges, "identity_checks", identity_checks, flush=True)


if __name__ == "__main__":
    execute()
