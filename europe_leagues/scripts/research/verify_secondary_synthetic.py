"""第131轮完全合成的数据接口、独立几何与BFGS检查；不读取真实训练队列。"""
import copy
from datetime import date, timedelta
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_latent_secondary import SPECS, PARENTS, mass_fit, secondary_context
from scripts.research_change_latent_affine import mass_fit as parent_fit
from scripts.research_change_shared_latent import auxiliary
from scripts.research_change_causal_latent_secondary import parent_invariants
from scripts.diagnose_change_latent_secondary_comparison import geometry
from scripts.research.round130_independent_affine import radial_design, scalar_objective, coefficients, bfgs
from scripts.diagnose_change_latent_affine_comparison import derivatives, probability
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest


def execute(workspace):
    output = workspace/"change_direction_round131_synthetic_2026-11-01.json"
    assert not output.exists()
    rng = np.random.default_rng(131)
    rows, raw, markets, secondary = [], {}, {}, {}
    for i in range(62):
        m = rng.dirichlet([4., 3., 4.]).tolist()
        ah = float((i % 7-3)*.25)
        ou = float(2.+(i % 5)*.25)
        ap = [float(1.7+rng.random()*.5), float(1.7+rng.random()*.5)]
        op = [float(1.7+rng.random()*.5), float(1.7+rng.random()*.5)]
        fields = {"handicap": ah, "totals_line": ou, "asian_prices": ap, "totals_prices": op,
            "asian_nonpush_stake_ratio": ap[1]/sum(ap), "totals_nonpush_stake_ratio": op[1]/sum(op)}
        q = {"id": f"synthetic_{i}", "date": str(date(2026, 6, 1)+timedelta(days=i)) if i < 60 else "2026-09-01",
            "league": "synthetic_league", "season": "2026" if i >= 30 else "2025",
            "home_id": i+1, "away_id": i+100, "label": i % 3,
            "conversion_trend_features": rng.normal(size=36).tolist(),
            "market_probability": m, "secondary_market_context": secondary_context(fields)}
        q["conversion_trend_features"][0] = 1.  # Exercise the variance floor on an unchanged column.
        raw[q["id"]] = {**q, "process_statistics": [rng.uniform(.1, 8., 8).tolist(),
                                                  rng.uniform(.1, 8., 8).tolist()]}
        q["training_auxiliary"] = auxiliary(raw[q["id"]]).tolist()
        markets[q["id"]], secondary[q["id"]] = copy.deepcopy(q), q["secondary_market_context"]
        rows.append(q)
    training, targets = rows[:60], rows[60:]
    result, maximum = [], 0.
    for name in SPECS:
        ps, record, grad = mass_fit(training, targets, name, True)
        _, previous, _ = parent_fit(training, targets, PARENTS[name], True)
        parent_invariants(record, previous)
        t, tt, _, pe = geometry(training, targets, raw, markets, secondary, record)
        labels = [q["label"] for q in training]
        logs = np.log([q["market_probability"] for q in training]).tolist()
        for j, q in enumerate(targets):
            u = radial_design(t, tt[j])
            v = record["target_affine_diagnostics"][j]["weights"]
            fit = bfgs(u, logs, labels, v)
            saved = record["target_affine_diagnostics"][j]
            value, gradient, _ = scalar_objective(fit.x, u, logs, labels, v)
            assert fit.success and max(abs(gradient)) < 1e-8
            assert abs(value-saved["objective"]) < 1e-12
            parameter_error = float(np.max(abs(fit.x-saved["beta"])))
            assert parameter_error < 2e-8
            probability_error = max(abs(a-b) for a, b in zip(probability(coefficients(fit.x)[0], q["market_probability"]), ps[j]))
            assert probability_error < 1e-8
            derivatives(u, logs, labels, v)
            maximum = max(maximum, parameter_error)
        changed = copy.deepcopy(targets)
        for q in changed:
            q.pop("label")
            q.pop("training_auxiliary")
        assert mass_fit(training, changed, name)[0] == ps
        for q in changed:
            q.update(label=2, training_auxiliary=[999.]*6)
        assert mass_fit(training, changed, name)[0] == ps
        result.append({"name": name, "training": 60, "targets": 2, "coordinates": grad,
                       "projection_error": pe, "parent_invariants": True, "target_pollution_invariant": True})
        print("SYNTHETIC_SECONDARY_PASS", name, grad, flush=True)
    paths = [Path(__file__).resolve(), ROOT/"scripts/research_change_latent_secondary.py",
             ROOT/"scripts/research_change_causal_latent_secondary.py",
             ROOT/"scripts/diagnose_change_latent_secondary_comparison.py"]
    receipt = {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "cases": result, "max_parameter_error": maximum,
        "source_hashes": {str(p): digest(p) for p in paths}, "production_activation": False}
    save(output, receipt)
    assert load(output) == receipt
    print("SYNTHETIC_SECONDARY_COMPLETE", maximum, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
