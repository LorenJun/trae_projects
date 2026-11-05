"""同联赛实际完整链OOF的局部贝叶斯误差修正与独立标量核验。"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research.research_incumbent_residual import save, stats, changes

SPECS = {f"{geometry}_prior{prior}": (geometry, prior)
         for geometry in ("probability", "probability_state") for prior in (10, 30)}
POLICY = {
    "baseline": "actual_round94_best", "training": "same_league_earlier_current_OOF_only",
    "same_beijing_day_exclusive": True, "full_denominator": 258,
    "minimum_prior_rows": 12, "minimum_effective_rows": 8,
    "probability_distance": "mean_squared_clr_difference_divided_by_0.5_squared",
    "state_distance": "eight_prior_standardized_fields_mean_squared_difference",
    "geometry_mix": "probability_only_or_equal_probability_state",
    "kernel": "exp_minus_half_distance_no_weight_renormalization",
    "correction": "(prior_plus_weighted_observed)/(prior_plus_weighted_expected)",
    "maximum_log_multiplier": .35, "specs": SPECS,
    "selector": "prior_20_predictions_positive_hit_gain_NLL_and_Brier_not_worse",
    "tie_break": "net_hits_then_NLL_then_fixed_spec_order",
    "previously_inspected_cohort": True, "untouched_holdout": False,
    "production_activation": False,
}


def state(r):
    x, p = r["change_features"], r["recent_poisson"]
    return [math.log(p[0]/p[2]), p[1], x[50], x[51], x[54], x[55], x[56], x[57]]


def calculate(past, target, spec, scalar=False):
    geometry, prior = spec
    b = target["baseline"]
    if len(past) < 12:
        return b, {"status": "cold", "ess": 0., "weights": []}
    a = np.array([state(r) for r in past])
    mean, scale = a.mean(axis=0), a.std(axis=0)
    scale[scale < 1e-12] = 1.
    target_clr = np.log(b)-np.log(b).mean()
    if scalar:
        w = []
        ts = state(target)
        for r in past:
            lp = [math.log(v) for v in r["baseline"]]
            center = math.fsum(lp)/3
            d = math.fsum((lp[k]-center-target_clr[k])**2 for k in range(3))/3/.5**2
            if geometry == "probability_state":
                rs = state(r)
                sd = math.fsum(((rs[k]-ts[k])/scale[k])**2 for k in range(8))/8
                d = (d+sd)/2
            w.append(math.exp(max(-700., -d/2)))
        ess = math.fsum(w)**2/math.fsum(v*v for v in w)
        observed = [math.fsum(v*int(r["label"] == k) for v, r in zip(w, past)) for k in range(3)]
        expected = [math.fsum(v*r["baseline"][k] for v, r in zip(w, past)) for k in range(3)]
        factors = [max(-.35, min(.35, math.log((prior+o)/(prior+e))))
                   for o, e in zip(observed, expected)]
        q = [b[k]*math.exp(factors[k]) for k in range(3)]
        prob = [v/math.fsum(q) for v in q]
    else:
        lp = np.log([r["baseline"] for r in past])
        d = np.square(lp-lp.mean(axis=1)[:, None]-target_clr).mean(axis=1)/.5**2
        if geometry == "probability_state":
            sd = np.square((a-np.array(state(target)))/scale).mean(axis=1)
            d = (d+sd)/2
        w = np.exp(np.maximum(-700., -d/2))
        ess = float(w.sum()**2/(w*w).sum())
        observed = w@np.eye(3)[[r["label"] for r in past]]
        expected = w@np.array([r["baseline"] for r in past])
        factors = np.clip(np.log((prior+observed)/(prior+expected)), -.35, .35)
        q = np.array(b)*np.exp(factors)
        prob = (q/q.sum()).tolist()
        w = w.tolist()
    active = ess >= 8
    return (prob if active else b), {
        "status": "active" if active else "insufficient_effective_rows",
        "ess": float(ess), "weights": w, "observed": list(map(float, observed)),
        "expected": list(map(float, expected)), "log_factors": list(map(float, factors))}


def choose(past):
    if len(past) < 20:
        return "round94_best"
    baseline = stats(past, "round94_best")
    eligible = []
    for i, name in enumerate(SPECS):
        candidate = stats(past, name)
        if (candidate["hits"] > baseline["hits"] and candidate["nll"] <= baseline["nll"]
                and candidate["brier"] <= baseline["brier"]):
            eligible.append((-candidate["hits"], candidate["nll"], i, name))
    return min(eligible)[-1] if eligible else "round94_best"


def execute(source, output, verify):
    paths = [source/"features.json", source/"predictions.json", Path(__file__),
             ROOT/"scripts/research/research_incumbent_residual.py"]
    hashes = {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    features, original = [json.loads(p.read_text()) for p in paths[:2]]
    fi = {r["id"]:r for r in features}
    data = []
    for r in original:
        f = fi[r["id"]]
        assert all(r[k] == f[k] for k in ("date", "league", "label", "goals"))
        data.append({**f, "baseline": r["arms"]["round94_best"]})
    assert len(data) == len({r["id"] for r in data}) == 258
    if verify:
        assert hashes == json.loads((output/"source_hashes.json").read_text())
        assert json.loads(json.dumps(POLICY)) == json.loads((output/"policy.json").read_text())
        saved = json.loads((output/"predictions.json").read_text())
        saved_folds = json.loads((output/"folds.json").read_text())
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json", POLICY)
        save(output/"source_hashes.json", hashes)
    rows, folds = [], []
    checks = {"prior_identity_checks": 0, "scalar_predictions": 0,
              "target_pollutions": 0, "future_pollutions": 0, "folds": 0}
    for day in sorted({r["date"] for r in data}):
        for league in sorted({r["league"] for r in data if r["date"] == day}):
            past = [r for r in data if r["league"] == league and r["date"] < day]
            targets = [r for r in data if r["league"] == league and r["date"] == day]
            prior = [r for r in rows if r["league"] == league and r["date"] < day]
            selected = choose(prior)
            fold = {"date":day, "league":league, "training_ids":[r["id"] for r in past],
                    "target_ids":[r["id"] for r in targets], "selected":selected,
                    "selection_ids":[r["id"] for r in prior], "evidence":{}}
            for r in past:
                assert r["date"] < day and r["league"] == league
                checks["prior_identity_checks"] += 1
            for target in targets:
                arms = {"round94_best":target["baseline"]}
                evidence = {}
                for name, spec in SPECS.items():
                    p, meta = calculate(past, target, spec)
                    arms[name], evidence[name] = p, meta
                    if verify:
                        ps, ms = calculate(past, target, spec, scalar=True)
                        np.testing.assert_allclose(ps, p, atol=1e-12, rtol=0)
                        for key in ("weights", "ess", "observed", "expected", "log_factors"):
                            if key in ms:
                                np.testing.assert_allclose(ms[key], meta[key], atol=1e-11, rtol=0)
                        checks["scalar_predictions"] += 1
                        dirty = copy.deepcopy(target)
                        dirty.update(label=2, goals=[999, 998], xg=[999., 998.])
                        assert calculate(past, dirty, spec) == (p, meta)
                        checks["target_pollutions"] += 1
                arms["prior_selected"] = arms[selected]
                row = {**{k:target[k] for k in ("id", "date", "league", "label", "home", "away")},
                       "arms":arms}
                rows.append(row)
                fold["evidence"][target["id"]] = evidence
            if verify:
                changed = copy.deepcopy(data)
                for r in changed:
                    if r["date"] >= day:
                        r.update(label=2, goals=[999, 998], baseline=[.98, .01, .01])
                rebuilt = [r for r in changed if r["date"] < day and r["league"] == league]
                assert rebuilt == past
                assert fold == saved_folds[len(folds)]
                checks["future_pollutions"] += 1
            folds.append(fold)
            checks["folds"] += 1
        print(day, len(rows), "verified" if verify else "computed", flush=True)
    names = list(rows[0]["arms"])
    summary = {"overall":{n:stats(rows, n) for n in names},
               "by_league":{l:{n:stats([r for r in rows if r["league"] == l], n) for n in names}
                            for l in sorted({r["league"] for r in rows})},
               "changes":{n:changes(rows, n) for n in names}}
    assert summary["overall"]["round94_best"]["hits"] == 153
    if verify:
        assert rows == saved and summary == json.loads((output/"summary.json").read_text())
        save(output/"verification.json", {"status":"PASS", **checks})
    else:
        save(output/"predictions.json", rows)
        save(output/"folds.json", folds)
        save(output/"summary.json", summary)
    print(json.dumps(summary["overall"], ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    execute(args.source.resolve(), args.output.resolve(), args.verify)
