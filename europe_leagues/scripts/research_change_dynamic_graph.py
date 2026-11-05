"""按时间衰减联合学习各队攻防与对手效应，使用全量原生历史。"""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scripts.research_change_direction import summarize
from scripts.research_change_shot_score import score_probs
from scripts.research_change_goal_distribution import tau

SPECS = {"graph_goals90": (90., 0., .03),
         "graph_mixed90": (90., .5, .03),
         "graph_mixed30": (30., .5, .06),
         "graph_mixed180": (180., .5, .015)}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_weight": .25, "previously_inspected_cohort": True, "untouched_holdout": False,
          "production_activation": False, "scope": "posthoc_research",
          "training_scope": "all_native_raw_prior_matches_no_window_cold_start_exclusion",
          "target_labels_or_events_consumed": False,
          "rho_candidates": [-.15, 0., .15]}


def fit_predict(past, targets, day, spec):
    half_life, xg_weight, ridge = spec
    teams = sorted({team for r in past for team in (r["home_id"], r["away_id"])})
    ids = {team: j for j, team in enumerate(teams)}
    assert all(team in ids for r in targets for team in (r["home_id"], r["away_id"]))
    n = len(teams)
    X = np.zeros((2*len(past), 2*n+2))
    T = np.zeros((2*len(targets), 2*n+2))
    def design(rows, matrix):
        for i, r in enumerate(rows):
            for s in (0, 1):
                matrix[2*i+s, ids[r[("home_id", "away_id")[s]]]] = 1.
                matrix[2*i+s, n+ids[r[("away_id", "home_id")[s]]]] = 1.
                matrix[2*i+s, -2] = 1.
                matrix[2*i+s, -1] = float(s == 0)
    design(past, X)
    design(targets, T)
    y = np.array([(1-xg_weight)*r["goals"][s]+xg_weight*r["xg"][s]
                  for r in past for s in (0, 1)])
    w = np.array([(.25 if r["season"] == "2025" else 1.)*np.exp(
        -np.log(2)*(date.fromisoformat(day)-date.fromisoformat(r["date"])).days/half_life)
                  for r in past for _ in (0, 1)])
    penalty = np.r_[np.full(2*n, ridge), .0001, .005]
    initial = np.zeros(X.shape[1])
    initial[-2] = np.log(max(.1, np.average(y, weights=w)))
    def objective(beta):
        log_mean = X@beta
        mean = np.exp(log_mean)
        loss = np.average(mean-y*log_mean, weights=w)+.5*np.sum(penalty*beta*beta)
        gradient = X.T@(w*(mean-y))/w.sum()+penalty*beta
        return loss, gradient
    result = minimize(objective, initial, jac=True, method="L-BFGS-B",
                      options={"maxiter": 500, "ftol": 1e-12, "gtol": 1e-8})
    assert result.success, "dynamic_graph_optimizer:"+str(result.message)
    means = np.clip(np.exp(T@result.x).reshape(-1, 2), .15, 5.)
    train_means = np.clip(np.exp(X@result.x).reshape(-1, 2), .15, 5.)
    def rho_loss(rho):
        return sum(-w[2*i]*np.log(tau(*r["goals"], *mu, rho))
                   for i, (r, mu) in enumerate(zip(past, train_means)))
    rho = min(POLICY["rho_candidates"], key=rho_loss)
    probabilities = [score_probs(mu, (12., 12.), "poisson", rho) for mu in means]
    return probabilities, {
        "teams": teams, "parameters": result.x.tolist(), "half_life": half_life,
        "rho": rho, "expected_goals": means.tolist(),
        "training_loss": float(result.fun), "maximum_training_date": max(r["date"] for r in past)}


def run(raw_path, source, output):
    raw_path, source, output = map(lambda p: Path(p).resolve(), (raw_path, source, output))
    assert output.parent.is_dir() and not output.exists()
    paths = [raw_path, source/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_shot_score.py",
             ROOT/"scripts/research_change_goal_distribution.py"]
    raw, before = [json.loads(p.read_text()) for p in paths[:2]]
    ri = {r["id"]: r for r in raw}
    assert len(raw) == len(ri) == 2156 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in raw if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            results = {n: fit_predict(past, [ri[r["id"]] for r in targets], day, spec)
                       for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "fits": {n: state for n, (_, state) in results.items()}})
            for j, r in enumerate(targets):
                arms = {"market": r["arms"]["market"],
                        "round13_best": r["arms"]["style_linear03_blend50_draw"]}
                for n, (ps, _) in results.items():
                    arms[n] = ps[j]
                    for weight in (.25, .5):
                        p = (1-weight)*np.array(arms["market"])+weight*np.array(ps[j])
                        name = n+"_blend"+str(int(weight*100))
                        arms[name] = p.tolist()
                        pd = arms["round13_best"][1]
                        cond = p[[0, 2]]/p[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "dynamic attack defence graph complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, data in (("predictions", rows), ("folds", folds), ("summary", summary),
                    ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True)[:5], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("raw", "source", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.raw, a.source, a.output)
