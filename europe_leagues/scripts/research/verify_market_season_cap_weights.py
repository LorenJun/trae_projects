"""158权重手算和日期隔离预检；不拟合真实模型。"""
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback
from scripts.research.research_market_season_cap_weights import weights, independent_weights


def rows(old, current):
    return [{"id": "old"+str(i), "season": "2025", "date": "2026-01-01", "label": i % 3}
            for i in range(old)]+[
        {"id": "current"+str(i), "season": "2026", "date": "2026-09-01", "label": i % 3}
        for i in range(current)]


def execute():
    output = WORK/"change_direction_round158_weight_preflight_2026-11-01.json"
    assert not output.exists()
    diagnostic_path = WORK/"change_direction_round154_leaf_season_support_2026-11-01.json"
    diagnostic = load(diagnostic_path)
    assert diagnostic["status"] == "PASS_AUDITED_LEAF_SEASON_SUPPORT_DIAGNOSTIC_ONLY"
    assert diagnostic["full_target_denominator"] == 258
    hashes = dict(diagnostic["source_hashes"])
    for p in (diagnostic_path, Path(__file__).resolve(),
              ROOT/"scripts/research/research_market_season_cap_weights.py",
              WORK/"change_direction_round158_preregistration_2026-11-01.md"):
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    cases = [(0, 0, .25, False), (1000, 0, .25, False), (0, 1, .25, False),
             (1000, 1, .026, True), (1000, 25, .05, True), (1000, 100, .125, True),
             (1000, 224, .249, True), (1000, 225, .25, False), (1000, 226, .25, False),
             (100, 1, .25, False), (200, 25, .25, False)]
    records = []
    for old, current, value, active in cases:
        past = rows(old, current)
        w, meta = weights(past)
        ww, mm = independent_weights(past)
        assert meta["old_row_weight"] == value and meta["cap_active"] == active
        assert np.array_equal(w, ww)
        for k, v in meta.items():
            if isinstance(v, float):
                assert abs(v-mm[k]) < 1e-10
            else:
                assert v == mm[k]
        assert w.tolist() == [value]*old+[1.]*current
        if current:
            assert meta["old_total_weight"] <= current+25+1e-12
        altered = copy.deepcopy(past)
        for r in altered:
            r.update(label=-999, goals=[999, 888], change_features=[777.]*132)
        pp, pm = weights(altered)
        assert np.array_equal(pp, w) and pm == meta
        records.append({"old": old, "current": current, **meta})
    # Each OOF day counts only its own earlier rows; outer/future labels and rows cannot enter.
    pool = rows(1000, 30)
    for i, r in enumerate(pool[1000:]):
        r["date"] = "2026-09-01" if i < 10 else "2026-09-02"
    past = [r for r in pool if r["date"] < "2026-09-02"]
    ww, mm = weights(past)
    assert mm["current_rows"] == 10 and mm["old_row_weight"] == .035
    poisoned = copy.deepcopy(pool)
    for r in poisoned:
        if r["date"] >= "2026-09-02":
            r["label"] = 999
    poisoned += [{"id": "future", "season": "2026", "date": "2026-11-01"}]
    wp, mp = weights([r for r in poisoned if r["date"] < "2026-09-02"])
    assert np.array_equal(ww, wp) and mm == mp
    rejected = 0
    for fn in (weights, independent_weights):
        try:
            fn([{"season": "1900"}])
        except AssertionError:
            rejected += 1
        else:
            raise AssertionError("unsupported_season_accepted")
    hashes_readback(hashes)
    save(output, {
        "status": "PASS_SEASON_CAP_WEIGHT_ARITHMETIC_ONLY_NO_FIT", "no_real_model_fit": True,
        "hand_and_scalar_cases": records, "target_result_pollution_controls": len(cases),
        "same_day_future_filter_control": 1, "unsupported_season_controls": rejected,
        "source_hashes": hashes, "production_activation": False})
    print("SEASON_CAP158_WEIGHT_PREFLIGHT_PASS", len(cases), rejected, len(hashes), flush=True)


if __name__ == "__main__":
    execute()
