"""第133轮真实字段、固定目标队列与父轮几何记录检查；不拟合模型。"""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research_change_group_information import prepare_inputs
from scripts.audit_change_secondary_market_sources import rebuild
from scripts.research_change_latent_conversion import inputs
from scripts.research.round132_independent_geometry import independent_inputs
from scripts.research_change_latent_multiscale import PARENTS


def execute(workspace):
    output = workspace/"change_direction_round133_input_fields_2026-11-01.json"
    assert not output.exists()
    parent = workspace/"change_direction_round132_2026-10-31"
    features = load(parent/"features.json")
    assert len(features) == 3686
    assert features == load(workspace/"change_direction_round131_2026-10-31/features.json")
    prices, _ = prepare_inputs(workspace/"change_direction_recovered_history_2026-10-31",
        workspace/"change_direction_round39_2026-10-31", workspace/"change_direction_round22_2026-10-31")
    markets = {q["id"]: q for q in prices}
    secondary, fields = rebuild(workspace)
    assert fields == load(workspace/"change_direction_round131_market_fields_2026-11-01.json")
    assert set(markets) == set(secondary) and len(markets) == 1433
    rows = []
    for q in features:
        assert q["conversion_trend_features"] == q["cp_features"][:18]+q["cp_features"][32:50]
        if q["id"] in markets:
            m = markets[q["id"]]
            assert all(q[k] == m[k] for k in ("id", "date", "league", "label"))
            rows.append({**q, "market_probability": m["market_probability"],
                         "secondary_market_context": secondary[q["id"]]})
    actual = inputs(rows)
    independent = independent_inputs(rows, markets, secondary)
    error = float(np.max(abs(actual-independent)))
    assert error < 1e-14 and actual.shape == (1433, 71)
    index = {q["id"]: q for q in features}
    before = load(workspace/"change_direction_round94_2026-10-31/predictions.json")
    queue = {q["id"] for q in before}
    seen, records = [], 0
    folds = load(parent/"folds.json")
    assert len(folds) == 88
    for fold in folds:
        training_ids = [q["id"] for q in features if q["date"] < fold["date"]
                        and q["league"] == fold["league"] and q["id"] in markets]
        assert fold["priced_training_ids"] == training_ids
        targets = [q for q in before if q["date"] == fold["date"] and q["league"] == fold["league"]]
        assert fold["target_ids"] == [q["id"] for q in targets]
        seen += fold["target_ids"]
        for name in PARENTS.values():
            record = fold["projections"][name]
            assert record["training_ids"] == record["supervision_ids"] == training_ids
            assert len(record["input_mean"]) == len(record["input_scale"]) == 71
            assert record["training_max_date"] < fold["date"]
            assert len(record["projection"]) == 71
            assert all(index[i]["date"] < fold["date"] and index[i]["league"] == fold["league"]
                       for i in record["training_ids"])
            records += 1
    assert len(seen) == len(set(seen)) == 258 and set(seen) == queue and records == 264
    paths = {str(Path(__file__).resolve()), str(parent/"features.json"), str(parent/"folds.json"),
        str(workspace/"change_direction_round94_2026-10-31/predictions.json"),
        str(ROOT/"scripts/research_change_latent_multiscale.py"),
        str(ROOT/"scripts/research_change_latent_conversion.py"),
        str(ROOT/"scripts/research/round132_independent_geometry.py"),
        str(workspace/"change_direction_round131_market_fields_2026-11-01.json")}
    paths.update(fields["source_hashes"])
    hashes = load(parent/"source_hashes.json")
    for p, sha in hashes.items():
        assert digest(p) == sha, p
        paths.add(p)
    result = {"status": "PASS_INPUT_FIELDS_ONLY", "no_real_model_fit": True,
        "native_history_rows": 3686, "priced_rows": 1433, "feature_dimension": 71,
        "independent_coordinates": int(actual.size), "max_input_error": error,
        "parent_projection_records_checked": records, "folds_checked": 88,
        "full_target_denominator": 258, "strict_prior_day_same_league_queue": True,
        "parent_full_verification_claimed": False, "production_activation": False,
        "source_hashes": {p: digest(p) for p in paths}}
    save(output, result)
    assert load(output) == result
    print("MULTISCALE_INPUT_FIELDS_PASS", actual.shape, records, len(seen), error, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
