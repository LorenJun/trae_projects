"""第136轮统一基准和收益门控合成检查；不拟合真实比赛。"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_uniform_gain import (
    SPECS, base_fit, base_independent, fit_predict, independent_checks)
from scripts.research.diagnose_scheme_gain_results import audit_records


def execute():
    rng = np.random.default_rng(136731)
    names = SPECS["uniform_expanded9_ridge0.3"]["names"]
    rows = [{"id": f"synthetic_{i}", "date": "2000-01-01", "league": "synthetic",
        "season": "2026" if i % 3 else "2025", "label": i % 3,
        "baseline": [.55, .20, .25], "change_features": rng.normal(0., .1, 125).tolist(),
        "arms": {n: [.20, .25, .55] if (i+j) % 2 else [.20, .55, .25]
            for j, n in enumerate(names)}} for i in range(90)]
    past, targets = rows[:-4], rows[-4:]
    ps, meta, info = base_fit(past, targets)
    assert meta["learned"]
    cases = [{"scheme": "uniform_baseline", **base_independent(past, targets, ps, meta, info)}]
    # Base outputs feed BOTH historical and target rows through the same explicit field.
    basepast = []
    for i, q in enumerate(rows):
        earlier = rows[:i]
        prob, m, _ = base_fit(earlier, [q])
        basepast.append({**q, "baseline": prob[0]})
    for n, spec in SPECS.items():
        ps, meta, info = fit_predict(basepast[:-4], basepast[-4:], spec)
        stats = independent_checks(basepast[:-4], basepast[-4:], spec, ps, meta, info)
        assert np.isfinite(ps).all() and np.isfinite(meta["gain_probabilities"]).all()
        cases.append({"scheme": n, **stats})
    agreement = [{**q, "arms": {n: q["baseline"] for n in names}} for q in rows]
    ps, meta, info = base_fit(agreement[:-4], agreement[-4:])
    assert not meta["learned"] and info is None and ps == [q["baseline"] for q in agreement[-4:]]
    base_independent(agreement[:-4], agreement[-4:], ps, meta, info)
    wrong = [{**q, "label": 1, "arms": {n: [.20, .25, .55] for n in names}} for q in rows]
    ps, meta, info = base_fit(wrong[:-4], wrong[-4:])
    assert not meta["learned"] and not meta["decisive_pairs"] and meta["all_disagreement_pairs"]
    base_independent(wrong[:-4], wrong[-4:], ps, meta, info)
    # Changing identity of a target, while keeping its actual inputs, cannot change the model.
    renamed = [{**q, "id": "renamed_"+q["id"]} for q in targets]
    assert base_fit(past, renamed)[:2] == base_fit(past, targets)[:2]
    native = {"p": {"date": "1999-12-31", "league": "synthetic"},
        "t": {"date": "2000-01-01", "league": "synthetic"}}
    folds = [{"date": "2000-01-01", "league": "synthetic", "target_ids": ["t"],
        "schemes": {"six": {"training_ids": ["p"]}, "nine": {"training_ids": []}}}]
    coverage = audit_records(folds, {"t": native["t"]}, native)
    assert coverage["all_target_ids_exactly_once"] == 1 and coverage["independent_scheme_training_sets"] == 2
    bad = [{**folds[0], "schemes": {"nine": {"training_ids": ["t"]}}}]
    try:
        audit_records(bad, {"t": native["t"]}, native)
    except AssertionError:
        pass
    else:
        raise AssertionError("target_in_scheme_training_not_rejected")
    paths = [Path(__file__).resolve(), ROOT/"scripts/research/research_uniform_gain.py",
        ROOT/"scripts/research/research_uniform_gain_pipeline.py",
        ROOT/"scripts/research/diagnose_scheme_gain_results.py",
        ROOT/"scripts/research/research_latent_gain_gate.py",
        ROOT/"scripts/research_change_spectral_advantage_gate.py",
        ROOT/"scripts/research_change_group_information.py",
        ROOT.parent/"change_direction_round136_preregistration_2026-11-01.md"]
    path = ROOT.parent/"change_direction_round136_synthetic_2026-11-01.json"
    assert not path.exists()
    save(path, {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "cases": cases, "agreement_no_fit": True, "both_wrong_no_fit": True,
        "target_identity_invariant": True, "scheme_risk_audit_positive_and_pollution_rejection": True,
        "source_hashes": {str(p): digest(p) for p in paths}})
    print("SYNTHETIC136_PASS", len(cases), flush=True)


if __name__ == "__main__":
    execute()
