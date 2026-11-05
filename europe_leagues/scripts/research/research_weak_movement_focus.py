"""弱优势样本加权/专项双头对照，继承首轮严格前日队列与数值核验。"""
import argparse
import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scripts.research import research_weak_movement_state as original

SPECS = {
    f"{family}_l2_{int(ridge)}": {"family": family, "ridge": ridge}
    for family in ("weighted_direction", "weighted_twohead", "weak_only_twohead")
    for ridge in (1., 4.)
}
POLICY = {
    **original.POLICY,
    "schema": "weak_movement_focused_training_research_v1",
    "families": SPECS,
    "training_weight": "weak1_other0.25_weighted_mean_variance_and_loss",
    "weak_only_min_rows": 8, "weak_only_min_nondraw": 6,
    "weighted_min_weak_rows": 8,
    "small_sample_shrink": "effective_Kish_n/(effective_Kish_n+40)",
    "hypothesis": "test_training_distribution_mismatch_after_first_registered_ablation",
    "cohort_previously_observed": True,
}


def head(past, names, ridge, kind, family, alternate=False):
    admitted = [r for r in past if r["admitted"]]
    weak = [r for r in admitted if r["weak"]]
    only = family == "weak_only_twohead"
    eligible = [r for r in (weak if only else admitted)
                if kind == "draw" or r["label"] != 1]
    ids = [r["id"] for r in eligible]
    if len(weak) < 8 or (not only and len(admitted) < 20) or len(eligible) < (
            6 if only and kind == "direction" else 8 if only else 12 if kind == "direction" else 20):
        return {"trained": False, "training_ids": ids, "kind": kind,
                "reason": "weak_training_support_insufficient"}
    weights = np.array([1. if r["weak"] else .25 for r in eligible])
    raw = np.array([[r["values"][k] for k in names] for r in eligible])
    mean = np.average(raw, axis=0, weights=weights)
    std = np.sqrt(np.average((raw-mean)**2, axis=0, weights=weights))
    scale = np.where(std >= 1e-4, std, 1.)
    X = np.c_[np.ones(len(raw)), np.clip((raw-mean)/scale, -3., 3.)]
    offset = np.array([np.log(r["base"][0]/r["base"][2]) if kind == "direction"
                       else original.logit(r["base"][1]) for r in eligible])
    y = np.array([r["label"] == (0 if kind == "direction" else 1) for r in eligible], float)
    def objective(beta):
        z = offset+X@beta
        loss = np.sum(weights*(np.logaddexp(0, z)-y*z))/sum(weights)+ridge/2*sum(beta**2)
        grad = X.T@(weights*(expit(z)-y))/sum(weights)+ridge*beta
        return float(loss), grad
    options = {"gtol": 1e-9, "maxiter": 600}
    if not alternate:
        options["ftol"] = 1e-15
    result = minimize(objective, np.zeros(X.shape[1]), jac=True,
                      method="BFGS" if alternate else "L-BFGS-B", options=options)
    gradient = float(max(abs(objective(result.x)[1])))
    if gradient > 1e-6:
        raise ValueError("focused_head_not_converged")
    effective = float(sum(weights)**2/sum(weights**2))
    return {"trained": True, "training_ids": ids, "kind": kind, "names": names,
            "ridge": ridge, "mean": mean.tolist(), "scale": scale.tolist(),
            "beta": result.x.tolist(), "gradient_max": gradient, "objective": float(result.fun),
            "shrink": effective/(effective+40), "effective_n": effective,
            "weak_rows": sum(r["weak"] for r in eligible), "weights": weights.tolist()}


def fit(past, league, spec, alternate=False):
    family = spec["family"]
    return {"direction": head(past, original.GENERIC+original.PROFILES[league],
                              spec["ridge"], "direction", family, alternate),
            "draw": head(past, original.DRAW, spec["ridge"], "draw", family, alternate)
                    if family != "weighted_direction" else {"trained": False, "reason": "disabled"}}


def evaluate(rows, alternate=False, poison=False):
    outputs, folds = [], []
    for league, day in sorted({(r["league"], r["date"]) for r in rows}):
        queue = copy.deepcopy(rows) if poison else rows
        if poison:
            for r in queue:
                if r["date"] >= day:
                    r["label"], r["goals"] = (r["label"]+1) % 3, [99, 0]
        past = [r for r in queue if r["league"] == league and r["date"] < day]
        models = {name: fit(past, league, spec, alternate) for name, spec in SPECS.items()}
        prior = [r for r in outputs if r["league"] == league and r["date"] < day]
        selected, receipt = original.choose(prior)
        targets = [r for r in rows if r["league"] == league and r["date"] == day]
        folds.append({"league": league, "date": day, "past_ids": [r["id"] for r in past],
                      "target_ids": [r["id"] for r in targets], "models": models,
                      "selected": selected, "selection_receipt": receipt})
        for r in targets:
            arms, modes = {"base": r["base"]}, {}
            for name, model in models.items():
                arms[name], modes[name] = original.predict(r, model)
            arms["prequential_selected"] = list(arms[selected])
            outputs.append({k: r[k] for k in ("id", "league", "date", "event", "match_id",
                "label", "goals", "weak", "admitted", "initial_final_switch")} |
                {"arms": arms, "modes": modes, "selected": selected})
    return outputs, folds


def main(out, verify=False):
    rows, hashes = original.inputs(ROOT.parent)
    hashes[str(Path(__file__))] = original.digest(__file__)
    # The shared metric/selector iterate the current fixed candidate names.
    original.SPECS = SPECS
    if not verify:
        if out.exists():
            raise ValueError("output_must_be_new")
        out.mkdir()
        original.dump(out/"registration.json", POLICY | {"source_hashes": hashes})
        original.dump(out/"input_rows.json", rows)
        outputs, folds = evaluate(rows)
        original.dump(out/"predictions.json", outputs)
        original.dump(out/"folds.json", folds)
        original.dump(out/"summary.json", original.statistics(outputs))
        latest = {league: {"cutoff": "2026-10-31", "research_only": True,
                          "models": {name: fit([r for r in rows if r["league"] == league], league, spec)
                                     for name, spec in SPECS.items()}}
                  for league in sorted({r["league"] for r in rows})}
        original.dump(out/"latest_models.json", latest)
        print(json.dumps(original.statistics(outputs)["full257"], ensure_ascii=False, indent=2))
        return
    assert hashes == original.read(out/"registration.json")["source_hashes"]
    assert rows == original.read(out/"input_rows.json")
    actual, folds = original.read(out/"predictions.json"), original.read(out/"folds.json")
    alt, af = evaluate(rows, alternate=True)
    poisoned, pf = evaluate(rows, poison=True)
    assert poisoned == actual and pf == folds
    error, models, dependencies = 0., 0, 0
    for f, a in zip(folds, af):
        assert f["selected"] == a["selected"]
        prior = [r for r in rows if r["league"] == f["league"] and r["date"] < f["date"]]
        assert f["past_ids"] == [r["id"] for r in prior]
        for name, spec in SPECS.items():
            for kind in ("direction", "draw"):
                if kind == "draw" and spec["family"] == "weighted_direction":
                    continue
                model = f["models"][name][kind]
                expected = [r for r in prior if r["admitted"]
                            and (spec["family"] != "weak_only_twohead" or r["weak"])
                            and (kind == "draw" or r["label"] != 1)]
                assert model["training_ids"] == [r["id"] for r in expected]
                dependencies += len(expected)
                if model["trained"]:
                    assert model["weights"] == [1. if r["weak"] else .25 for r in expected]
                    models += 1
                    error = max(error, max(abs(x-y) for x, y in
                        zip(model["beta"], a["models"][name][kind]["beta"])))
    for r, a in zip(actual, alt):
        for name in r["arms"]:
            error = max(error, max(abs(x-y) for x, y in zip(r["arms"][name], a["arms"][name])))
            assert original.top(r["arms"][name]) == original.top(a["arms"][name])
            if not r["weak"] or not r["admitted"]:
                assert r["arms"][name] == r["arms"]["base"]
    assert error < 1e-7
    assert original.statistics(actual) == original.read(out/"summary.json")
    for league, entry in original.read(out/"latest_models.json").items():
        for name, spec in SPECS.items():
            assert fit([r for r in rows if r["league"] == league], league, spec) == entry["models"][name]
    verification = {"status": "PASS", "folds": len(folds), "actual_fitted_heads": models,
                    "training_dependency_checks": dependencies, "targets": len(rows),
                    "maximum_alternative_optimizer_error": error,
                    "target_same_day_future_poison": True, "nonweak_preserved": True,
                    "production_activation": False}
    original.dump(out/"verification.json", verification)
    original.dump(out/"manifest.json", {"files": {p.name: original.digest(p)
                                                for p in sorted(out.iterdir())
                                                if p.is_file() and p.name != "manifest.json"}})
    print(json.dumps(verification, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    main(args.output, args.verify)
