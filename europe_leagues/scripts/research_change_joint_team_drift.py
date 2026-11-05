"""逐日联合估计球队攻防水平和斜率；完整三盘队列的研究对照。"""
import argparse
import copy
from datetime import date
import hashlib
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.stats import poisson
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize
from scripts.research_change_market_residual import snapshot_index
from domain.market_quality import assess_full_real_market
from domain.direction_market_cohort import reparse_asian

SPECS = {"joint_level": False, "joint_drift": True}
POLICY = {
    "league_independent": True, "same_beijing_day_exclusive": True,
    "raw_native_pool": 3908, "full_target_denominator": 258,
    "old_gap_days": 2, "current_gap_days": 1,
    "old_weight": .25, "current_weight": 1., "half_life_days": 90.,
    "response": "half_real_goals_half_native_xg",
    "time_coordinate": "negative_age_days_div90_clipped_minus4_to0",
    "level_ridge": .03, "slope_ridge": .3,
    "intercept_ridge": .0001, "home_ridge": .005,
    "specs": SPECS, "score_family": "independent_poisson_rho0",
    "mean_bounds": [.15, 5.], "score_support": 45,
    "fixed_probability_blends": {"market": .25, "round94": .25},
    "team_ids": "existing_native_numeric_ids_no_name_guess",
    "unseen_team": "league_intercept_and_home_effect_no_exclusion",
    "scope": "previously_inspected_postmatch_research",
    "untouched_holdout": False, "production_activation": False,
}


def matrix(rows, teams, day, drift):
    ids = {team: k for k, team in enumerate(teams)}
    n = len(teams)
    x = np.zeros((2*len(rows), (4 if drift else 2)*n+2))
    for i, r in enumerate(rows):
        age = (date.fromisoformat(day)-date.fromisoformat(r["date"])).days
        time = np.clip(-age/90., -4., 0.)
        for s in (0, 1):
            attack, defense = r[("home_id", "away_id")[s]], r[("away_id", "home_id")[s]]
            if attack in ids:
                x[2*i+s, ids[attack]] = 1.
                if drift:
                    x[2*i+s, 2*n+ids[attack]] = time
            if defense in ids:
                x[2*i+s, n+ids[defense]] = 1.
                if drift:
                    x[2*i+s, 3*n+ids[defense]] = time
            x[2*i+s, -2:] = [1., float(s == 0)]
    return x


def objective(beta, x, y, w, penalty):
    z = x@beta
    mu = np.exp(z)
    return (float(w@(mu-y*z)+.5*np.sum(penalty*beta**2)),
            x.T@(w*(mu-y))+penalty*beta)


def fit(past, targets, day, drift):
    teams = sorted({t for r in past for t in (r["home_id"], r["away_id"])})
    assert all(t.isdigit() for t in teams)
    x, t = matrix(past, teams, day, drift), matrix(targets, teams, day, drift)
    y = np.array([.5*(r["goals"][s]+r["xg"][s]) for r in past for s in (0, 1)])
    w = np.array([(.25 if r["season"] != "2026" else 1.)*2**(
        -(date.fromisoformat(day)-date.fromisoformat(r["date"])).days/90.)
        for r in past for _ in (0, 1)])
    w /= w.sum()
    n = len(teams)
    penalty = np.r_[np.full(2*n, .03),
                    np.full(2*n if drift else 0, .3), .0001, .005]
    initial = np.zeros(x.shape[1])
    initial[-2] = np.log(max(.1, float(w@y)))
    result = minimize(objective, initial, args=(x, y, w, penalty), jac=True,
        method="L-BFGS-B", options={"maxiter": 600, "ftol": 1e-13, "gtol": 1e-8})
    assert result.success, result.message
    mu = np.clip(np.exp(t@result.x).reshape(-1, 2), .15, 5.)
    ps = []
    for mh, ma in mu:
        joint = np.outer(poisson.pmf(np.arange(45), mh), poisson.pmf(np.arange(45), ma))
        p = np.array([np.tril(joint, -1).sum(), np.trace(joint), np.triu(joint, 1).sum()])
        ps.append((p/p.sum()).tolist())
    meta = {"teams": teams, "parameters": result.x.tolist(),
            "expected_goals": mu.tolist(), "loss": float(result.fun),
            "maximum_gradient": float(abs(result.jac).max())}
    return ps, meta, (x, t, y, w, penalty)


def independent(past, targets, day, drift, ps, meta, info, gradients):
    x, t, y, w, penalty = info
    beta = np.array(meta["parameters"])
    ids, n = {team: k for k, team in enumerate(meta["teams"])}, len(meta["teams"])
    for j, r in enumerate(targets):
        means = []
        for s in (0, 1):
            z = beta[-2]+(beta[-1] if s == 0 else 0.)
            a, d = r[("home_id", "away_id")[s]], r[("away_id", "home_id")[s]]
            if a in ids:
                z += beta[ids[a]]
            if d in ids:
                z += beta[n+ids[d]]
            # All targets are at time zero, so drift columns vanish.
            means.append(min(5., max(.15, math.exp(z))))
        np.testing.assert_allclose(means, meta["expected_goals"][j], atol=1e-12, rtol=0)
        p = [0., 0., 0.]
        for h in range(45):
            for a in range(45):
                mass = math.exp(-sum(means)+h*math.log(means[0])+a*math.log(means[1])
                                -math.lgamma(h+1)-math.lgamma(a+1))
                p[0 if h > a else 1 if h == a else 2] += mass
        np.testing.assert_allclose(np.array(p)/sum(p), ps[j], atol=1e-12, rtol=0)
    # Independently reconstruct every training row, including age and slopes.
    xx = np.zeros_like(x)
    yy, ww = [], []
    for i, r in enumerate(past):
        age = (date.fromisoformat(day)-date.fromisoformat(r["date"])).days
        assert age >= (1 if r["season"] == "2026" else 2)
        for s in (0, 1):
            a, d = ids[r[("home_id", "away_id")[s]]], ids[r[("away_id", "home_id")[s]]]
            xx[2*i+s, a] = xx[2*i+s, n+d] = 1.
            if drift:
                xx[2*i+s, 2*n+a] = xx[2*i+s, 3*n+d] = max(-4., -age/90.)
            xx[2*i+s, -2:] = [1., 1.-s]
            yy.append((float(r["goals"][s])+float(r["xg"][s]))/2)
            ww.append((1. if r["season"] == "2026" else .25)*math.exp(-math.log(2)*age/90))
    np.testing.assert_array_equal(xx, x)
    np.testing.assert_array_equal(yy, y)
    np.testing.assert_allclose(np.array(ww)/sum(ww), w, atol=1e-14, rtol=0)
    scalar = sum(weight*(math.exp(float(z))-target*float(z))
                 for weight, target, z in zip(w, y, xx@beta))
    scalar += .5*sum(a*b*b for a, b in zip(penalty, beta))
    assert abs(scalar-meta["loss"]) < 1e-10
    assert abs(objective(beta, x, y, w, penalty)[1]).max() < 2e-6
    if gradients:
        probe = np.random.default_rng(100731).normal(0., .01, len(beta))
        _, grad = objective(probe, x, y, w, penalty)
        for k in range(len(beta)):
            hi, lo = probe.copy(), probe.copy()
            hi[k] += 1e-5
            lo[k] -= 1e-5
            finite = (objective(hi, x, y, w, penalty)[0]-
                      objective(lo, x, y, w, penalty)[0])/2e-5
            assert abs(finite-grad[k]) < 1e-6
        return len(beta)
    return 0


def execute(workspace, output, verify, receipt):
    source = workspace/"change_direction_recovered_history_2026-10-31"
    priced = workspace/"change_direction_round39_2026-10-31"
    incumbent = workspace/"change_direction_round94_2026-10-31"
    raw, before = load(source/"raw.json"), load(incumbent/"predictions.json")
    ri = {r["id"]: r for r in raw}
    prices = {r["id"]: r for r in load(priced/"features.json")}
    assert len(raw) == len(ri) == 3908 and len(before) == 258
    paths = {str(Path(__file__)), str(source/"raw.json"), str(incumbent/"predictions.json"),
             str(priced/"features.json")}
    for parent in (source, priced, incumbent):
        for p, digest in load(parent/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
            paths.add(p)
    for name in ("change_direction_round66_verification_2026-10-31.json",
                 "change_direction_round39_verification_2026-10-31.json",
                 "change_direction_round94_verification_2026-10-31.json"):
        p = workspace/name
        assert load(p)["status"] == "PASS"
        paths.add(str(p))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    archives = [Path(p) for p in paths if p.endswith(".gz")]
    assert len(archives) == 1
    indexed = snapshot_index(archives[0])
    for r in before:
        assert all(r[k] == ri[r["id"]][k] for k in ("id", "date", "league", "label", "goals"))
        evidence = prices[r["id"]]["market_evidence"]
        snapshot = (load(Path(evidence["path"])) if "path" in evidence else
                    indexed[evidence["canonical_snapshot_sha256"]])
        assert assess_full_real_market(reparse_asian(snapshot)[0])["passed"], r["id"]
        np.testing.assert_array_equal(prices[r["id"]]["arms"]["market"], r["arms"]["market"])
    if verify:
        assert not receipt.exists() and POLICY == load(output/"policy.json")
        assert hashes == load(output/"source_hashes.json")
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json", POLICY)
        save(output/"source_hashes.json", hashes)
    rows, folds, probed = [], [], set()
    stats = {"complete_refits": 0, "target_pollution": 0, "independent_training_designs": 0,
             "scalar_score_distributions": 0, "gradient_coordinates": 0}
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in raw if r["league"] == league and
                    (date.fromisoformat(day)-date.fromisoformat(r["date"])).days >=
                    (1 if r["season"] == "2026" else 2)]
            originals = [r for r in before if r["date"] == day and r["league"] == league]
            targets = [ri[r["id"]] for r in originals]
            fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                    "target_ids": [r["id"] for r in targets], "fits": {}}
            results = {}
            for name, drift in SPECS.items():
                ps, meta, info = fit(past, targets, day, drift)
                results[name], fold["fits"][name] = ps, meta
                stats["complete_refits"] += 1
                if verify:
                    stats["gradient_coordinates"] += independent(
                        past, targets, day, drift, ps, meta, info, league not in probed)
                    stats["independent_training_designs"] += 1
                    stats["scalar_score_distributions"] += len(targets)
                    changed = copy.deepcopy(targets)
                    for r in changed:
                        r.update(goals=[99, 88], xg=[77., 66.], label=2,
                                 process_statistics=[[999.]*8]*2)
                    altered, changed_meta, _ = fit(past, changed, day, drift)
                    assert altered == ps and changed_meta == meta
                    stats["target_pollution"] += 1
            probed.add(league)
            folds.append(fold)
            for j, r in enumerate(originals):
                base = r["arms"]["advantage_ridge3"]
                arms = {"market": r["arms"]["market"], "round22_best": r["arms"]["round22_best"],
                        "round94_best": base}
                for name, ps in results.items():
                    arms[name] = ps[j]
                    arms[name+"_market25"] = (.25*np.array(ps[j])+.75*np.array(arms["market"])).tolist()
                    arms[name+"_round94_25"] = (.25*np.array(ps[j])+.75*np.array(base)).tolist()
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print(day, len(rows), stats["complete_refits"], "verified" if verify else "trained", flush=True)
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    summary = summarize(rows, list(rows[0]["arms"]))
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    if verify:
        assert rows == load(output/"predictions.json")
        assert folds == load(output/"folds.json") and summary == load(output/"summary.json")
        save(receipt, {"status": "PASS", "full_target_denominator": 258, "target_folds": 88,
                       **stats, "production_activation": False, "untouched_holdout": False})
    else:
        for n, value in (("predictions", rows), ("folds", folds), ("summary", summary)):
            save(output/(n+".json"), value)
    print("PASS" if verify else [(k, v["hits"]) for k, v in summary["overall"].items()], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--receipt", type=Path)
    a = parser.parse_args()
    execute(a.workspace.resolve(), a.output.resolve(), a.verify,
            a.receipt.resolve() if a.receipt else None)
