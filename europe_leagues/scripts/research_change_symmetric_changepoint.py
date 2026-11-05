"""攻防变点方向奇对称/平局偶对称的联赛独立结构检验。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from scripts.research_change_three_seasons import load, save
from scripts.research_change_group_information import weights
from scripts.research_change_direction import summarize

POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "full_target_denominator": 258, "real_three_market_training_pool": 1433,
          "odd_dimension": 19, "even_dimension": 38, "parameters": 59,
          "odd_center": 0., "odd_scale": "prior_weighted_RMS",
          "even_scale": "prior_weighted_mean_and_standard_deviation",
          "constant_scale": 1., "slopes_l2": .3, "intercept_l2": .1,
          "direction_and_draw_bound": .6, "class_corrections": ["a", "d", "-a"],
          "venue_orientation": "factual_home_plus1_reflected_view_minus1",
          "old_weight": .25, "current_weight": 1., "fixed_model_blend": .25,
          "selection": "none", "scope": "previously_inspected_postmatch_research",
          "untouched_holdout": False, "production_activation": False}


def blocks(rows):
    v = np.array([r["cp_features"] for r in rows])
    assert v.shape[1] == 38
    return v[:, :19], np.c_[abs(v[:, :19]), v[:, 19:]]


def prepare(past, targets):
    odd, even = blocks(past)
    to, te = blocks(targets)
    wn = weights(past)/weights(past).sum()
    os = np.sqrt(wn@(odd**2))
    os[os < 1e-12] = 1.
    em = wn@even
    es = np.sqrt(wn@((even-em)**2))
    es[es < 1e-12] = 1.
    x, t = np.c_[np.ones(len(past)), odd/os], np.c_[np.ones(len(targets)), to/os]
    e, u = np.c_[np.ones(len(past)), (even-em)/es], np.c_[np.ones(len(targets)), (te-em)/es]
    return x, e, t, u, (os, em, es)


def objective(params, x, e, offset, y, wn):
    ba, bd = params[:20], params[20:]
    a, d = .6*np.tanh(x@ba/.6), .6*np.tanh(e@bd/.6)
    z = offset+np.c_[a, d, -a]
    p = softmax(z, axis=1)
    residual = p-np.eye(3)[y]
    pa, pd = np.r_[.1, np.full(19, .3)], np.r_[.1, np.full(38, .3)]
    loss = wn@(logsumexp(z, axis=1)-z[np.arange(len(y)), y])
    loss += .5*(sum(pa*ba**2)+sum(pd*bd**2))
    ga = x.T@(wn*(residual[:, 0]-residual[:, 2])*(1-(a/.6)**2))+pa*ba
    gd = e.T@(wn*residual[:, 1]*(1-(d/.6)**2))+pd*bd
    return float(loss), np.r_[ga, gd]


def predict(x, e, offset, params):
    a, d = .6*np.tanh(x@params[:20]/.6), .6*np.tanh(e@params[20:]/.6)
    return softmax(offset+np.c_[a, d, -a], axis=1).tolist()


def fit(past, targets):
    x, e, t, u, scaling = prepare(past, targets)
    offset = np.log([r["market_probability"] for r in past])
    y, wn = np.array([r["label"] for r in past]), weights(past)/weights(past).sum()
    args = x, e, offset, y, wn
    result = minimize(objective, np.zeros(59), args=args, jac=True, method="L-BFGS-B",
        options={"maxiter": 600, "ftol": 1e-12, "gtol": 1e-8})
    assert result.success, result.message
    target_offset = np.log([r["market_probability"] for r in targets])
    ps = predict(t, u, target_offset, result.x)
    return ps, (result.x, args, t, u, target_offset, scaling)


def verify_math(past, targets, ps, info, gradients):
    params, args, t, u, offset, (os, em, es) = info
    wn = args[-1]
    rawo, rawe = blocks(past)
    np.testing.assert_allclose(os, np.where(np.sqrt(sum(w*v*v for w, v in zip(wn, rawo))) < 1e-12,
        1., np.sqrt(sum(w*v*v for w, v in zip(wn, rawo)))), atol=1e-10, rtol=0)
    mean = sum(w*v for w, v in zip(wn, rawe))
    std = np.sqrt(sum(w*(v-mean)**2 for w, v in zip(wn, rawe)))
    np.testing.assert_allclose(mean, em, atol=1e-10, rtol=0)
    np.testing.assert_allclose(np.where(std < 1e-12, 1., std), es, atol=1e-10, rtol=0)
    for r, p in zip(targets, ps):
        odd, even = blocks([r])
        xv, ev = np.r_[1., odd[0]/os], np.r_[1., (even[0]-em)/es]
        a = .6*np.tanh(sum(v*b for v, b in zip(xv, params[:20]))/.6)
        d = .6*np.tanh(sum(v*b for v, b in zip(ev, params[20:]))/.6)
        z = np.log(r["market_probability"])+[a, d, -a]
        ex = np.exp(z-max(z))
        np.testing.assert_allclose(ex/ex.sum(), p, atol=1e-11, rtol=0)
    # Reversing viewpoint includes venue sign. It is not a fictitious match.
    reversed_ps = predict(-t, u, offset[:, ::-1], params)
    np.testing.assert_allclose(np.array(reversed_ps)[:, ::-1], ps, atol=1e-12, rtol=0)
    probe = np.random.default_rng(102731).normal(0., .005, 59)
    value, gradient = objective(probe, *args)
    probs = predict(args[0], args[1], args[2], probe)
    independent = sum(-w*np.log(p[int(y)]) for w, p, y in zip(wn, probs, args[3]))
    penalty = np.r_[.1, np.full(19, .3), .1, np.full(38, .3)]
    independent += .5*sum(a*b*b for a, b in zip(penalty, probe))
    assert abs(value-independent) < 1e-12
    independent_gradient = penalty*probe
    for weight, xv, ev, mp, label in zip(wn, args[0], args[1], np.exp(args[2]), args[3]):
        a = .6*np.tanh(sum(v*b for v, b in zip(xv, probe[:20]))/.6)
        d = .6*np.tanh(sum(v*b for v, b in zip(ev, probe[20:]))/.6)
        z = np.log(mp)+[a, d, -a]
        exponent = np.exp(z-max(z))
        p = exponent/exponent.sum()
        residual = [p[k]-int(k == label) for k in range(3)]
        for k in range(20):
            independent_gradient[k] += weight*xv[k]*(residual[0]-residual[2])*(1-(a/.6)**2)
        for k in range(39):
            independent_gradient[20+k] += weight*ev[k]*residual[1]*(1-(d/.6)**2)
    np.testing.assert_allclose(independent_gradient, gradient, atol=1e-11, rtol=0)
    assert abs(objective(params, *args)[1]).max() < 2e-6
    coordinates = 0
    if gradients:
        for k in range(59):
            hi, lo = probe.copy(), probe.copy()
            hi[k] += 1e-5
            lo[k] -= 1e-5
            finite = (objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5
            assert abs(finite-gradient[k]) < 1e-6
            coordinates += 1
    return coordinates


def execute(workspace, output, verify, receipt):
    source = workspace/"change_direction_round101_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31/features.json"
    features = load(source/"features.json")
    prices = {r["id"]: r["arms"]["market"] for r in load(priced)}
    data = [{**r, "market_probability": prices[r["id"]]} for r in features if r["id"] in prices]
    fi = {r["id"]: r for r in data}
    before, control = load(incumbent/"predictions.json"), load(source/"predictions.json")
    ci = {r["id"]: r for r in control}
    assert len(data) == 1433 and len(before) == len(ci) == 258
    paths = {str(Path(__file__)), str(source/"features.json"), str(source/"predictions.json"),
             str(incumbent/"predictions.json"), str(priced)}
    paths.update(load(source/"source_hashes.json"))
    for suffix in ("verification", "metrics", "input_audit"):
        p = workspace/f"change_direction_round101_{suffix}_2026-10-31.json"
        assert load(p)["status"] == "PASS"
        paths.add(str(p))
    risk = workspace/"change_direction_round101_day_risk_audit_2026-10-31.json"
    assert load(risk)["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    paths.add(str(risk))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    for p, d in load(source/"source_hashes.json").items():
        assert hashes[p] == d
    if verify:
        assert not receipt.exists() and hashes == load(output/"source_hashes.json")
        assert POLICY == load(output/"policy.json")
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"source_hashes.json", hashes)
        save(output/"policy.json", POLICY)
    rows, folds, probed = [], [], set()
    stats = {"complete_refits": 0, "all_fold_target_pollution": 0,
             "independent_scalers": 0, "scalar_probabilities": 0,
             "reflected_view_targets": 0, "gradient_coordinates": 0,
             "all_fold_scalar_gradient_coordinates": 0}
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in data if r["league"] == league and r["date"] < day]
            originals = [r for r in before if r["league"] == league and r["date"] == day]
            targets = [fi[r["id"]] for r in originals]
            for r in originals:
                assert all(fi[r["id"]][k] == r[k] for k in ("id", "date", "league", "label", "goals"))
            ps, info = fit(past, targets)
            stats["complete_refits"] += 1
            if verify:
                stats["gradient_coordinates"] += verify_math(past, targets, ps, info, league not in probed)
                stats["independent_scalers"] += 1
                stats["scalar_probabilities"] += len(targets)
                stats["reflected_view_targets"] += len(targets)
                stats["all_fold_scalar_gradient_coordinates"] += 59
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[99, 88], xg=[77., 66.])
                assert fit(past, changed)[0] == ps
                stats["all_fold_target_pollution"] += 1
            probed.add(league)
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(originals):
                base = r["arms"]["advantage_ridge3"]
                arms = {"market": r["arms"]["market"], "round22_best": r["arms"]["round22_best"],
                        "round94_best": base, "symmetric_cp": ps[j],
                        "symmetric_cp_market25": (.25*np.array(ps[j])+.75*np.array(r["arms"]["market"])).tolist(),
                        "symmetric_cp_round94_25": (.25*np.array(ps[j])+.75*np.array(base)).tolist()}
                for name in ("cp_offset", "cp_offset_market25", "cp_offset_round94_25"):
                    arms["round101_"+name] = ci[r["id"]]["arms"][name]
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print(day, len(rows), "verified" if verify else "trained", flush=True)
    summary = summarize(rows, list(rows[0]["arms"]))
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    for p, d in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == d
    if verify:
        assert rows == load(output/"predictions.json")
        assert folds == load(output/"folds.json") and summary == load(output/"summary.json")
        save(receipt, {"status": "PASS", "full_target_denominator": 258, **stats,
                       "production_activation": False, "untouched_holdout": False})
    else:
        for name, value in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(name+".json"), value)
    print("PASS" if verify else [(n, m["hits"]) for n, m in summary["overall"].items()], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace", type=Path, default=ROOT.parent)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--verify", action="store_true")
    p.add_argument("--receipt", type=Path)
    a = p.parse_args()
    execute(a.workspace.resolve(), a.output.resolve(), a.verify,
            a.receipt.resolve() if a.receipt else None)
