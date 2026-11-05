"""追加28项无信息常数时，应回到43维父模型：合成负对照。"""
from pathlib import Path
from datetime import date, timedelta
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_latent_conversion import SPECS, PARENTS, mass_fit, parent_invariants
from scripts.research_change_latent_secondary import mass_fit as previous_fit
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest


def execute(workspace):
    output = workspace/"change_direction_round132_constant_control_2026-11-01.json"
    assert not output.exists()
    rng = np.random.default_rng(13243)
    rows = []
    for i in range(47):
        trend = rng.normal(size=36).tolist()
        cp = trend[:18]+[2.]*14+trend[18:]+[-3.]*14
        rows.append({"id": f"constant_control_{i}", "date": str(date(2026, 6, 1)+timedelta(days=i))
            if i < 45 else "2026-09-01", "league": "synthetic_league", "season": "2026" if i >= 20 else "2025",
            "label": i % 3, "conversion_trend_features": trend, "cp_features": cp,
            "market_probability": rng.dirichlet([4., 3., 4.]).tolist(),
            "secondary_market_context": rng.normal(size=4).tolist(),
            "training_auxiliary": rng.normal(size=6).tolist()})
    records = []
    for name in SPECS:
        ps, current, _ = mass_fit(rows[:45], rows[45:], name, True)
        old, previous, _ = previous_fit(rows[:45], rows[45:], PARENTS[name], True)
        parent_invariants(current, previous)
        error = float(np.max(abs(np.asarray(ps)-old)))
        assert error < 1e-12
        assert np.max(abs(np.asarray(current["projection"])[43:])) < 1e-12
        records.append({"name": name, "max_probability_error": error,
                        "zero_information_projection": True, "training_rows": 45, "targets": 2})
        print("CONVERSION_CONSTANT_CONTROL_PASS", name, error, flush=True)
    paths = [Path(__file__).resolve(), ROOT/"scripts/research_change_latent_conversion.py",
             ROOT/"scripts/research_change_latent_secondary.py"]
    receipt = {"status": "PASS_SYNTHETIC_CONSTANT_CONTROL", "no_real_model_fit": True,
        "cases": records, "source_hashes": {str(p): digest(p) for p in paths}, "production_activation": False}
    save(output, receipt)
    assert load(output) == receipt


if __name__ == "__main__":
    execute(ROOT.parent)
