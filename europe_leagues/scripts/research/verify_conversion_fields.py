"""只核对已有历史与原盘口的71维组装，不拟合真实模型。"""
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
from scripts.research_change_latent_secondary import inputs as previous_inputs
from scripts.research.round132_independent_geometry import independent_inputs


def execute(workspace):
    output = workspace/"change_direction_round132_input_fields_2026-11-01.json"
    assert not output.exists()
    parent = workspace/"change_direction_round131_2026-10-31"
    features = load(parent/"features.json")
    assert len(features) == 3686
    for q in features:
        assert len(q["cp_features"]) == 64
        assert q["conversion_trend_features"] == q["cp_features"][:18]+q["cp_features"][32:50]
    prices, _ = prepare_inputs(workspace/"change_direction_recovered_history_2026-10-31",
        workspace/"change_direction_round39_2026-10-31", workspace/"change_direction_round22_2026-10-31")
    markets = {q["id"]: q for q in prices}
    secondary, fields = rebuild(workspace)
    assert fields == load(workspace/"change_direction_round131_market_fields_2026-11-01.json")
    assert set(markets) == set(secondary) and len(markets) == 1433
    rows = []
    for q in features:
        if q["id"] in markets:
            m = markets[q["id"]]
            assert all(q[k] == m[k] for k in ("id", "date", "league", "label"))
            rows.append({**q, "market_probability": m["market_probability"],
                         "secondary_market_context": secondary[q["id"]]})
    actual = inputs(rows)
    independent = independent_inputs(rows, markets, secondary)
    error = float(np.max(abs(actual-independent)))
    assert error < 1e-14
    np.testing.assert_array_equal(actual[:, :43], previous_inputs(rows))
    paths = {str(Path(__file__).resolve()), str(parent/"features.json"),
        str(ROOT/"scripts/research_change_latent_conversion.py"),
        str(ROOT/"scripts/research/round132_independent_geometry.py"),
        str(workspace/"change_direction_round131_market_fields_2026-11-01.json")}
    paths.update(fields["source_hashes"])
    paths.update(load(parent/"source_hashes.json"))
    for p, sha in load(parent/"source_hashes.json").items():
        assert digest(p) == sha, p
    result = {"status": "PASS_INPUT_FIELDS_ONLY", "no_real_model_fit": True,
        "native_history_rows": 3686, "priced_rows": 1433, "feature_dimension": 71,
        "independent_coordinates": int(actual.size), "max_input_error": error,
        "original_43_coordinate_prefix_exact": True, "all_history_cp_trend_mapping_exact": True,
        "source_hashes": {p: digest(p) for p in paths}, "production_activation": False}
    save(output, result)
    assert load(output) == result
    print("CONVERSION_INPUT_FIELDS_PASS", actual.shape, error, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
