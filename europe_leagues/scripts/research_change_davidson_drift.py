"""三季同源ID的动态Davidson实力/平局倾向，过去比赛联合拟合。"""
import argparse
from datetime import date
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

SPECS = {"davidson180": (180, False), "davidson365": (365, False),
         "davidson_drift180": (180, True), "davidson_drift365": (365, True)}


def matrices(past, targets, day, drift):
    teams = sorted({t for r in past for t in (r["home_id"], r["away_id"])})
    index = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    # Team contest strength, tie affinity, optional yearly strength drift,
    # global home edge and global tie log-odds.
    size = 2*n+(n if drift else 0)+2
    def create(rows):
        X = np.zeros((len(rows), 3, size))
        for j, r in enumerate(rows):
            age = (date.fromisoformat(r["date"])-date.fromisoformat(day)).days/365
            for side, key in enumerate(("home_id", "away_id")):
                t = index.get(r[key])
                if t is None:
                    continue
                sign = 1. if side == 0 else -1.
                X[j, 0, t] += sign/2
                X[j, 2, t] -= sign/2
                X[j, 1, n+t] += .5
                if drift:
                    X[j, 0, 2*n+t] += age*sign/2
                    X[j, 2, 2*n+t] -= age*sign/2
            X[j, 0, -2], X[j, 2, -2], X[j, 1, -1] = .5, -.5, 1.
        return X
    return create(past), create(targets), teams


def fit_predict(past, targets, spec):
    half, drift = spec
    days = {r["date"] for r in targets}
    assert len(days) == 1
    day = next(iter(days))
    assert all(r["date"] < day for r in past)
    X, T, teams = matrices(past, targets, day, drift)
    n, f = len(teams), X.shape[2]
    ages = np.array([(date.fromisoformat(day)-date.fromisoformat(r["date"])).days for r in past])
    weights = np.array([.25 if r["season"] != "2026" else 1. for r in past])*2**(-ages/half)
    weights /= weights.sum()
    y = np.array([r["label"] for r in past])
    truth = np.eye(3)[y]
    penalty = np.r_[np.full(n, .015), np.full(n, .03),
                    np.full(n, .1) if drift else np.empty(0), .001, .001]
    assert len(penalty) == f
    initial = np.zeros(f)
    pdraw = float(weights@(y == 1))
    initial[-1] = np.log(2*max(.05, pdraw)/max(.05, 1-pdraw))
    initial[-2] = .3
    def objective(beta):
        z = np.einsum("ncf,f->nc", X, beta)
        loss = weights@(logsumexp(z, axis=1)-z[np.arange(len(y)), y])
        residual = (softmax(z, axis=1)-truth)*weights[:, None]
        grad = np.einsum("nc,ncf->f", residual, X)+penalty*beta
        return loss+.5*np.sum(penalty*beta**2), grad
    fitted = minimize(objective, initial, jac=True, method="L-BFGS-B",
                      options={"maxiter": 400, "ftol": 1e-12, "gtol": 1e-8})
    assert fitted.success, fitted.message
    return softmax(np.einsum("ncf,f->nc", T, fitted.x), axis=1).tolist(), {
        "teams": teams, "parameters": fitted.x.tolist(), "training_loss": float(fitted.fun)}


def run(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    raw = load(source/"raw.json")
    ri = {r["id"]: r for r in raw}
    before = load(incumbent/"predictions.json")
    assert len(raw) == 3908 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in raw if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            outputs = {n: fit_predict(past, [ri[r["id"]] for r in targets], spec)
                       for n, spec in SPECS.items()}
            folds.append({"league": league, "date": day, "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets],
                          "fits": {n: fit for n, (_, fit) in outputs.items()}})
            for j, r in enumerate(targets):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for n, (p, _) in outputs.items():
                    arms[n] = p[j]
                    for w in (.25, .5):
                        q = w*np.array(p[j])+(1-w)*best
                        name = n+"_incumbent"+str(int(100*w))
                        arms[name] = q.tolist()
                        cond = q[[0, 2]]/q[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "dynamic Davidson folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": {
        **load(source/"policy.json"), "raw_history_rows": 3908,
        "training_cold_history": "all_prior_native_matches",
        "model": "Davidson_logistic_contest_strength_team_tie_affinity_optional_time_drift",
        "yearly_strength_drift": "linear_in_training_time_with_ridge_0.1",
        "team_strength_ridge": .015, "team_tie_ridge": .03,
        "unknown_team": "zero_shrunken_effect_not_inferred_identity", "target_goals_consumed": False}}
    for n, v in (("predictions", rows), ("folds", folds), ("summary", summary), ("specs", SPECS)):
        save(output/(n+".json"), v)
    paths = [source/"raw.json", incumbent/"predictions.json", Path(__file__)]
    save(output/"source_hashes.json", {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "incumbent", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(*[Path(x).resolve() for x in (a.source, a.incumbent, a.output)])
