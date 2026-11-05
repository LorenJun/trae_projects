"""真实历史比分相对定价泊松的密度残差，覆盖全部比分和平局。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_priced_goal_distribution import poisson
from scripts.research_change_direction import summarize

N = np.arange(81)
D = N[:, None]-N[None, :]
TOTAL = N[:, None]+N[None, :]
SCOPES = {
    "absolute": np.minimum(abs(D), 5),
    "signed": np.clip(D, -5, 5)+5,
    "pace_draw": np.minimum(TOTAL, 7)*2+(D == 0),
    "joint": np.minimum(TOTAL, 7)*6+np.minimum(abs(D), 5)}
SPECS = {f"density_{scope}_prior{prior}": (scope, prior)
         for scope in SCOPES for prior in (10, 40)}
POLICY = {"scope": "postmatch_refetch_research", "production_activation": False,
          "league_independent": True, "same_beijing_day_exclusive": True,
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "old_weight": .25, "density_ratio_bound": [.5, 2.],
          "prior": "neutral_score_density", "target_goals_consumed": False}


def matrix(r):
    h, a = r["priced_features"][:2]
    q = poisson(h)[:, None]*poisson(a)[None, :]
    return q/q.sum()


def fit_predict(past, targets, spec):
    scope, prior = spec
    bins = SCOPES[scope].astype(int)
    size = bins.max()+1
    observed, expected = np.zeros(size), np.zeros(size)
    for r in past:
        w = .25 if r["season"] == "2025" else 1.
        gh, ga = r["goals"]
        assert max(gh, ga) <= 80
        observed[bins[gh, ga]] += w
        expected += w*np.bincount(bins.ravel(), weights=matrix(r).ravel(), minlength=size)
    correction = np.clip((observed+prior)/(expected+prior), .5, 2.)
    output = []
    for r in targets:
        q = matrix(r)*correction[bins]
        q /= q.sum()
        output.append([float(q[D > 0].sum()), float(np.trace(q)), float(q[D < 0].sum())])
    return output


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    features, before = [json.loads((source/(n+".json")).read_text())
                        for n in ("features", "predictions")]
    assert len(features) == 1433 and len(before) == 258
    fi = {r["id"]: r for r in features}
    paths = [source/"features.json", source/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_priced_goal_distribution.py",
             ROOT/"scripts/research_change_direction.py"]
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            ps = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                  for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past]})
            for j, r in enumerate(targets):
                best = r["arms"]["round13_best"]
                arms = {"market": r["arms"]["market"], "round13_best": best,
                        "pricing_poisson": r["arms"]["pricing_poisson"]}
                for n, p in ps.items():
                    arms[n] = p[j]
                    arms[n+"_blend50"] = (.5*np.array(p[j])+.5*np.array(arms["market"])).tolist()
                    pd = p[j][1]
                    cond = np.array(best)[[0, 2]]/sum(np.array(best)[[0, 2]])
                    arms[n+"_old_direction"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                    cond = np.array(p[j])[[0, 2]]/sum(np.array(p[j])[[0, 2]])
                    arms[n+"_old_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "score density residual complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "feature_rows": len(features)}
    for n, data in (("predictions", rows), ("folds", folds), ("summary", summary),
                    ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(),
                           key=lambda item: item[1]["hits"], reverse=True)[:5], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.source, a.output)
