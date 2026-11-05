"""第132轮纯合成全链数值检查，无真实队列拟合。"""
import copy
from datetime import date, timedelta
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_latent_conversion import SPECS, PARENTS, inputs, mass_fit, parent_invariants
from scripts.research_change_latent_secondary import mass_fit as parent_fit, secondary_context
from scripts.research_change_shared_latent import auxiliary
from scripts.research.round132_independent_geometry import geometry, independent_inputs
from scripts.research.round130_independent_affine import radial_design, scalar_objective, coefficients, bfgs
from scripts.diagnose_change_latent_affine_comparison import derivatives, probability
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest


def execute(workspace):
    output = workspace/"change_direction_round132_synthetic_2026-11-01.json"
    assert not output.exists()
    rng = np.random.default_rng(132)
    rows, raw, markets, secondary = [], {}, {}, {}
    for i in range(62):
        ap, op = (rng.uniform(1.7, 2.2, 2).tolist() for _ in range(2))
        fields = {"handicap": float((i % 7-3)*.25), "totals_line": float(2.+(i % 5)*.25),
            "asian_prices": ap, "totals_prices": op, "asian_nonpush_stake_ratio": ap[1]/sum(ap),
            "totals_nonpush_stake_ratio": op[1]/sum(op)}
        cp = rng.normal(size=64).tolist()
        cp[0], cp[18] = 1., 2.  # Constant old and new columns.
        q = {"id": f"synthetic132_{i}", "date": str(date(2026, 6, 1)+timedelta(days=i))
             if i < 60 else "2026-09-01", "league": "synthetic_league",
             "season": "2026" if i >= 30 else "2025", "home_id": i+1, "away_id": i+100,
             "label": i % 3, "cp_features": cp, "conversion_trend_features": cp[:18]+cp[32:50],
             "market_probability": rng.dirichlet([4., 3., 4.]).tolist(),
             "secondary_market_context": secondary_context(fields)}
        raw[q["id"]] = {**q, "process_statistics": [rng.uniform(.1, 8., 8).tolist(),
                                                   rng.uniform(.1, 8., 8).tolist()]}
        q["training_auxiliary"] = auxiliary(raw[q["id"]]).tolist()
        markets[q["id"]], secondary[q["id"]] = copy.deepcopy(q), q["secondary_market_context"]
        rows.append(q)
    np.testing.assert_allclose(inputs(rows), independent_inputs(rows, markets, secondary), atol=1e-14, rtol=0)
    damaged = copy.deepcopy(rows)
    damaged[0]["cp_features"][0] += 1.
    try:
        inputs(damaged)
    except AssertionError:
        pass
    else:
        raise AssertionError("mismatched historical summary was accepted")
    training, targets = rows[:60], rows[60:]
    cases, maximum, max_probability = [], 0., 0.
    for name in SPECS:
        ps, record, grad = mass_fit(training, targets, name, True)
        _, previous, _ = parent_fit(training, targets, PARENTS[name], True)
        parent_invariants(record, previous)
        t, tt, _, pe = geometry(training, targets, raw, markets, secondary, record)
        labels = [q["label"] for q in training]
        logs = np.log([q["market_probability"] for q in training]).tolist()
        for j, q in enumerate(targets):
            u = radial_design(t, tt[j])
            saved = record["target_affine_diagnostics"][j]
            v = saved["weights"]
            fit = bfgs(u, logs, labels, v)
            value, gradient, _ = scalar_objective(fit.x, u, logs, labels, v)
            assert fit.success and max(abs(gradient)) < 1e-8
            assert abs(value-saved["objective"]) < 1e-12
            parameter_error = float(np.max(abs(fit.x-saved["beta"])))
            assert parameter_error < 2e-8
            probability_error = max(abs(a-b) for a, b in
                zip(probability(coefficients(fit.x)[0], q["market_probability"]), ps[j]))
            assert probability_error < 1e-8
            derivatives(u, logs, labels, v)
            maximum, max_probability = max(maximum, parameter_error), max(max_probability, probability_error)
        changed = copy.deepcopy(targets)
        for q in changed:
            q.pop("label")
            q.pop("training_auxiliary")
        assert mass_fit(training, changed, name)[0] == ps
        for q in changed:
            q.update(label=2, training_auxiliary=[999.]*6)
        assert mass_fit(training, changed, name)[0] == ps
        cases.append({"name": name, "training": 60, "targets": 2, "coordinates": grad,
            "projection_error": pe, "parent_prefix_invariants": True, "target_pollution_invariant": True})
        print("SYNTHETIC_CONVERSION_PASS", name, grad, flush=True)
    paths = [Path(__file__).resolve(), ROOT/"scripts/research_change_latent_conversion.py",
        ROOT/"scripts/research/round132_independent_geometry.py", ROOT/"scripts/research_change_latent_secondary.py",
        ROOT/"scripts/research/round130_independent_affine.py"]
    receipt = {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True, "cases": cases,
        "max_parameter_error": maximum, "max_probability_error": max_probability,
        "input_mismatch_rejected": True, "source_hashes": {str(p): digest(p) for p in paths},
        "production_activation": False}
    save(output, receipt)
    assert load(output) == receipt
    print("SYNTHETIC_CONVERSION_COMPLETE", maximum, max_probability, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
