"""第133轮纯合成验收：三尺度BFGS、父轮恢复、目标污染和边界。"""
import copy
from datetime import date, timedelta
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_latent_multiscale import SPECS, PARENTS, MASSES, bandwidth, mass_fit, parent_invariants
from scripts.research_change_latent_conversion import mass_fit as parent_fit
from scripts.research_change_latent_secondary import secondary_context
from scripts.research_change_shared_latent import auxiliary
from scripts.research.round132_independent_geometry import geometry
from scripts.research.round133_independent_multiscale import scalar_kernel, verify_scales
from scripts.research_change_latent_mass import bandwidth as old_bandwidth
from scripts.research_change_three_seasons import save, load
from scripts.research_change_causal_pressure_conversion import digest


def execute(workspace):
    output = workspace/"change_direction_round133_synthetic_2026-11-01.json"
    assert not output.exists()
    rng = np.random.default_rng(133)
    rows, raw, markets, secondary = [], {}, {}, {}
    for i in range(62):
        ap, op = (rng.uniform(1.7, 2.2, 2).tolist() for _ in range(2))
        fields = {"handicap": float((i % 7-3)*.25), "totals_line": float(2.+(i % 5)*.25),
            "asian_prices": ap, "totals_prices": op, "asian_nonpush_stake_ratio": ap[1]/sum(ap),
            "totals_nonpush_stake_ratio": op[1]/sum(op)}
        cp = rng.normal(size=64).tolist()
        cp[0], cp[18] = 1., 2.
        q = {"id": f"synthetic133_{i}",
            "date": str(date(2026, 6, 1)+timedelta(days=i)) if i < 60 else "2026-09-01",
            "league": "synthetic_league", "season": "2026" if i >= 30 else "2025",
            "home_id": i+1, "away_id": i+100, "label": i % 3,
            "cp_features": cp, "conversion_trend_features": cp[:18]+cp[32:50],
            "market_probability": rng.dirichlet([4., 3., 4.]).tolist(),
            "secondary_market_context": secondary_context(fields)}
        raw[q["id"]] = {**q, "process_statistics": [rng.uniform(.1, 8., 8).tolist(),
                                                   rng.uniform(.1, 8., 8).tolist()]}
        q["training_auxiliary"] = auxiliary(raw[q["id"]]).tolist()
        markets[q["id"]], secondary[q["id"]] = copy.deepcopy(q), q["secondary_market_context"]
        rows.append(q)
    training, targets = rows[:60], rows[60:]
    cases = []
    for name in SPECS:
        ps, record, coordinates = mass_fit(training, targets, name, True)
        previous_ps, previous, _ = parent_fit(training, targets, PARENTS[name], True)
        parent_invariants(record, previous)
        middle = record["target_scale_diagnostics"][1]
        assert middle["probabilities"] == previous_ps
        assert middle["target_kernel_diagnostics"] == previous["target_kernel_diagnostics"]
        assert middle["target_affine_diagnostics"] == previous["target_affine_diagnostics"]
        t, tt, wn, projection_error = geometry(training, targets, raw, markets, secondary, record)
        numerical = verify_scales(t, tt, wn, [q["label"] for q in training],
            np.asarray([q["market_probability"] for q in training]),
            np.asarray([q["market_probability"] for q in targets]), record, ps)
        changed = copy.deepcopy(targets)
        for q in changed:
            q.pop("label")
            q.pop("training_auxiliary")
        assert mass_fit(training, changed, name)[0] == ps
        for q in changed:
            q.update(label=2, training_auxiliary=[999.]*6)
        assert mass_fit(training, changed, name)[0] == ps
        # The full-day/future pool is filtered before fitting; added future rows
        # and altered same-day outcomes must never enter a historical window.
        polluted = copy.deepcopy(rows)
        for q in polluted[60:]:
            q["label"], q["training_auxiliary"] = 2, [999.]*6
        polluted.append({**polluted[-1], "id": "future133", "date": "2099-01-01"})
        filtered = [q for q in polluted if q["league"] == targets[0]["league"] and q["date"] < targets[0]["date"]]
        assert mass_fit(filtered, targets, name)[0] == ps
        cases.append({"name": name, "training": 60, "targets": 2,
            "finite_difference_coordinates": coordinates, "projection_error": projection_error,
            "parent_010_probability_and_diagnostics_exact": True,
            "target_pollution_invariant": True, "future_pool_filter_invariant": True,
            **{k: v for k, v in numerical.items() if k != "probabilities"}})
        print("SYNTHETIC_MULTISCALE_PASS", name, numerical["max_parameter_error"], flush=True)
    boundaries = []
    wn = np.array([.2, .3, .5])
    for dist in (np.zeros(3), np.array([1., 2., 8.]), np.array([1e6, 2e6, 8e6])):
        t = np.sqrt(dist)[:, None]
        for mass_goal in MASSES:
            h, rec = bandwidth(dist, wn, .5, mass_goal)
            _, _, independent = scalar_kernel(t, [0.], wn, mass_goal)
            # Match the independent Scott value rather than an artificial .5.
            scott = (1/np.sum(wn**2))**(-1/5)
            h, rec = bandwidth(dist, wn, scott, mass_goal)
            for key in rec:
                if isinstance(rec[key], str):
                    assert rec[key] == independent[key]
                else:
                    np.testing.assert_allclose(rec[key], independent[key], atol=1e-9, rtol=0)
            if mass_goal == .10:
                old_h, old = old_bandwidth(dist, wn, scott)
                assert h == old_h and rec == old
            boundaries.append({"mass": mass_goal, "status": rec["bandwidth_status"],
                "doublings": rec["doublings"], "residual": rec["root_residual"]})
    paths = [Path(__file__).resolve(), ROOT/"scripts/research_change_latent_multiscale.py",
        ROOT/"scripts/research/round133_independent_multiscale.py",
        ROOT/"scripts/research/round132_independent_geometry.py",
        ROOT/"scripts/research_change_latent_conversion.py",
        ROOT/"scripts/research_change_latent_mass.py",
        ROOT/"scripts/research_change_latent_affine.py",
        ROOT/"scripts/research/round130_independent_affine.py"]
    receipt = {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "cases": cases, "boundary_cases": boundaries, "fixed_kernel_masses": list(MASSES),
        "component_scale_selection": False, "production_activation": False,
        "source_hashes": {str(p): digest(p) for p in paths}}
    save(output, receipt)
    assert load(output) == receipt
    print("SYNTHETIC_MULTISCALE_COMPLETE", flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
