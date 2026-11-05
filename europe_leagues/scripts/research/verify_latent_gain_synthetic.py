"""第135轮合成门控与独立验收，无真实模型拟合。"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_latent_gain_gate import SPECS, fit_predict, vector, independent_checks
from scripts.research_change_expanded_advantage_gate import vector as legacy_vector, NAMES as LEGACY


def execute():
    rng = np.random.default_rng(135731)
    names = SPECS["gain_expanded9_ridge0.3"]["names"]
    rows = []
    for i in range(90):
        b = [.55, .20, .25]
        row = {"id": str(i), "date": "2000-01-01", "league": "synthetic",
            "season": "2026" if i % 3 else "2025", "label": i % 3, "baseline": b,
            "change_features": rng.normal(0., .1, 125).tolist(),
            "arms": {n: [.20, .25, .55] if (i+j) % 2 else [.20, .55, .25]
                     for j, n in enumerate(names)}}
        rows.append(row)
    for row in rows:
        for n in LEGACY:
            assert vector(row, n, LEGACY) == legacy_vector(row, n)
    target = rows[-4:]
    cases = []
    for name, spec in SPECS.items():
        ps, meta, info = fit_predict(rows[:-4], target, spec)
        assert meta["learned"] and len(meta["selected"]) == 4
        scaler = info[0]
        assert np.isfinite(scaler.scale_).all() and np.min(scaler.var_) >= -1e-12
        assert np.isfinite(ps).all() and np.isfinite(meta["gain_probabilities"]).all()
        stats = independent_checks(rows[:-4], target, spec, ps, meta, info)
        cases.append({"scheme": name, "status": "PASS", **stats,
            "minimum_scaler_variance": float(scaler.var_.min()),
            "scaler_and_probabilities_finite": True})
    # No disagreements: deterministic incumbent, no supervised fitting.
    agreement = [{**r, "arms": {n: r["baseline"] for n in names}} for r in rows]
    ps, meta, info = fit_predict(agreement[:-4], agreement[-4:], SPECS["gain_expanded9_ridge0.3"])
    assert not meta["learned"] and info is None and ps == [r["baseline"] for r in agreement[-4:]]
    # Both baseline and candidate wrong: no gain-supervision pairs.
    wrong = [{**r, "label": 1, "arms": {n: [.20, .25, .55] for n in names}} for r in rows]
    _, meta, info = fit_predict(wrong[:-4], wrong[-4:], SPECS["gain_expanded9_ridge0.3"])
    assert not meta["learned"] and not meta["decisive_pairs"] and len(meta["disagreement_pairs"]) > 0
    paths = [Path(__file__).resolve(),
        ROOT/"scripts/research/research_latent_gain_gate.py",
        ROOT/"scripts/research/research_latent_history_oof.py",
        ROOT/"scripts/research/research_latent_gain_pipeline.py",
        ROOT/"scripts/research/build_latent_gain_verified_report.py",
        ROOT/"scripts/research_change_expanded_advantage_gate.py",
        ROOT/"scripts/research_change_spectral_advantage_gate.py",
        ROOT.parent/"change_direction_round135_preregistration_2026-11-01.md"]
    path = ROOT.parent/"change_direction_round135_synthetic_2026-11-01.json"
    assert not path.exists()
    save(path, {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True, "cases": cases,
        "legacy_vector_exact": True, "agreement_no_fit": True, "both_wrong_no_fit": True,
        "source_hashes": {str(p): digest(p) for p in paths}})
    print("GAIN_SYNTHETIC135_PASS", len(cases), flush=True)


if __name__ == "__main__":
    execute()
