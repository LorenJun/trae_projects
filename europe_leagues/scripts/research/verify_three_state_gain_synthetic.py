"""三状态模型合成验收；不读取真实队列结果或拟合真实比赛。"""
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_three_state_gain import SPECS, fit_predict, independent_checks
from scripts.research.diagnose_scheme_gain_results import audit_records


def execute():
    rng = np.random.default_rng(137731)
    names = next(s["names"] for n, s in SPECS.items() if "expanded9" in n)
    rows = [{"id": f"synthetic_{i}", "date": "2000-01-01", "league": "synthetic",
        "season": "2026" if i % 3 else "2025", "label": i % 3,
        "baseline": [.55, .20, .25], "change_features": rng.normal(0., .1, 125).tolist(),
        "arms": {n: [.20, .25, .55] for n in names}} for i in range(90)]
    cases = []
    for n, spec in SPECS.items():
        p, m, info = fit_predict(rows[:-4], rows[-4:], spec)
        assert m["learned"] and set(m["supervision_states"]) == {0, 1, 2}
        stats = independent_checks(rows[:-4], rows[-4:], spec, p, m, info)
        assert np.isfinite(m["state_probabilities"]).all()
        np.testing.assert_allclose(np.asarray(m["state_probabilities"]).sum(axis=2), 1., atol=1e-12)
        cases.append({"scheme": n, **stats})
        # A separable synthetic process must trigger beneficial replacement.
        favorable = [{**q, "label": 2 if i % 10 < 8 else i % 2}
            for i, q in enumerate(rows)]
        pp, mm, ii = fit_predict(favorable[:-4], favorable[-4:], spec)
        assert mm["learned"] and all(c != "uniform_baseline" for c in mm["selected"])
        independent_checks(favorable[:-4], favorable[-4:], spec, pp, mm, ii)
        for sample in (
            [{**q, "arms": {a: q["baseline"] for a in names}} for q in rows],
            [{**q, "label": 1} for q in rows],
            [{**q, "label": 0 if i % 2 else 2} for i, q in enumerate(rows)],
            rows[:2]+rows[-4:]):
            pp, mm, ii = fit_predict(sample[:-4], sample[-4:], spec)
            assert not mm["learned"] and ii is None
            assert pp == [q["baseline"] for q in sample[-4:]]
            independent_checks(sample[:-4], sample[-4:], spec, pp, mm, ii)
        renamed = [{**q, "id": "renamed_"+q["id"]} for q in rows[-4:]]
        assert fit_predict(rows[:-4], renamed, spec)[:2] == (p, m)
    native = {"p": {"date": "1999-12-31", "league": "synthetic"},
        "t": {"date": "2000-01-01", "league": "synthetic"}}
    folds = [{"date": "2000-01-01", "league": "synthetic", "target_ids": ["t"],
        "schemes": {"six": {"training_ids": ["p"]}, "nine": {"training_ids": ["p"]}}}]
    assert audit_records(folds, {"t": native["t"]}, native)["all_target_ids_exactly_once"] == 1
    polluted = copy.deepcopy(folds)
    polluted[0]["schemes"]["nine"]["training_ids"] = ["t"]
    try:
        audit_records(polluted, {"t": native["t"]}, native)
    except AssertionError:
        pass
    else:
        raise AssertionError("same_day_contamination_not_rejected")
    paths = [Path(__file__).resolve(), ROOT/"scripts/research/research_three_state_gain.py",
        ROOT/"scripts/research/research_three_state_gain_pipeline.py",
        ROOT/"scripts/research/research_latent_gain_gate.py",
        ROOT/"scripts/research/research_uniform_gain.py",
        ROOT/"scripts/research/diagnose_scheme_gain_results.py",
        ROOT/"scripts/research_change_group_information.py",
        ROOT.parent/"change_direction_round137_preregistration_2026-11-01.md"]
    receipt = ROOT.parent/"change_direction_round137_synthetic_2026-11-01.json"
    assert not receipt.exists()
    save(receipt, {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "cases": cases, "three_states_and_beneficial_selection": True,
        "agreement_missing_class_small_sample_baseline": True,
        "target_identity_invariant": True, "same_day_pollution_rejection": True,
        "source_hashes": {str(p): digest(p) for p in paths}})
    print("SYNTHETIC137_PASS", len(cases), flush=True)


if __name__ == "__main__":
    execute()
