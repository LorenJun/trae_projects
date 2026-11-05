"""因果局部水平/斜率过滤，预测下一场过程状态而非只比较均值。"""
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_joint_markets import fit_predict
from scripts.research_change_direction import summarize

SPECS = {f"trend_q{q}_r{ridge}": (q, ridge) for q in (.03, .1) for ridge in (.3, 3.)}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_gap_days": 2, "new_gap_days": 1, "maximum_team_window": 14,
          "native_numeric_ids_only": True, "old_weight": .25,
          "state_space": "log1p_process_and_goals_local_level_and_slope",
          "measurement_noise": 1., "previously_inspected_cohort": True,
          "maximum_transition_weeks": 12., "maximum_abs_log_slope_per_week": .25,
          "bounded_filter_not_unconstrained_gaussian_posterior": True,
          "untouched_holdout": False, "production_activation": False,
          "scope": "postmatch_refetch_research", "full_market_denominator": 258}


def observation(r, side):
    v = r["process_statistics"][side][:6]+[r["goals"][side], r["goals"][1-side]]
    assert len(v) == 8 and all(np.isfinite(x) and x >= 0 for x in v)
    return np.log1p(v)


def forecast(history, cutoff, q):
    if not history:
        return [np.nan]*40+[0.]
    level = observation(*history[0])
    mean = np.c_[level, np.zeros(8)]
    covariance = np.repeat(np.eye(2)[None], 8, axis=0)
    previous = date.fromisoformat(history[0][0]["date"])
    innovation = np.zeros(8)
    for r, side in history[1:]:
        current = date.fromisoformat(r["date"])
        step = min(12., max(1/7, (current-previous).days/7))
        transition = np.array([[1., step], [0., 1.]])
        mean = mean@transition.T
        covariance = transition[None]@covariance@transition.T[None]+np.diag([q, q/10])[None]*step
        innovation = observation(r, side)-mean[:, 0]
        gain = covariance[:, :, 0]/(covariance[:, 0, 0, None]+1.)
        mean += gain*innovation[:, None]
        covariance -= gain[:, :, None]*covariance[:, None, 0, :]
        mean[:, 1] = np.clip(mean[:, 1], -.25, .25)
        previous = current
    step = min(12., max(1/7, (date.fromisoformat(cutoff)-previous).days/7))
    transition = np.array([[1., step], [0., 1.]])
    predicted = mean@transition.T
    uncertainty = transition[None]@covariance@transition.T[None]+np.diag([q, q/10])[None]*step
    return np.r_[predicted[:, 0], mean[:, 1], predicted[:, 0]-level,
                 innovation, np.sqrt(np.maximum(0., uncertainty[:, 0, 0])), len(history)/14].tolist()


def build(raw, rows, q):
    enriched = []
    for r in rows:
        gap = 2 if r["season"] == "2025" else 1
        cutoff = date.fromisoformat(r["date"])
        vectors, dependencies = [], []
        for team in (r["home_id"], r["away_id"]):
            history = [(a, int(a["away_id"] == team)) for a in raw if
                a["league"] == r["league"] and team in (a["home_id"], a["away_id"]) and
                (cutoff-date.fromisoformat(a["date"])).days >= gap]
            history.sort(key=lambda a: (a[0]["date"], a[0]["id"]))
            history = history[-14:]
            vectors.append(np.array(forecast(history, r["date"], q)))
            dependencies.append([a["id"] for a, _ in history])
        extra = np.r_[vectors[0]-vectors[1], (vectors[0]+vectors[1])/2].tolist()
        assert len(extra) == 82
        enriched.append({**r, "trend_features": extra, "trend_dependency_ids": dependencies,
                         "style_features": r["style_features"]+extra})
    return enriched


def run(raw_source, source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    raw = json.loads((raw_source/"raw.json").read_text())
    base = json.loads((source/"features.json").read_text())
    before = {r["id"]: r for r in json.loads((incumbent/"predictions.json").read_text())}
    assert len(raw) == 2156 and len(base) == 1433 and len(before) == 258
    features = {str(q): build(raw, base, q) for q in (.03, .1)}
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before.values()}):
        for league in sorted({r["league"] for r in before.values() if r["date"] == day}):
            ps = {}
            ids = [r["id"] for r in base if r["league"] == league and r["date"] == day and r["id"] in before]
            for name, (q, ridge) in SPECS.items():
                data = features[str(q)]
                past = [r for r in data if r["league"] == league and r["date"] < day]
                targets = [r for r in data if r["id"] in ids]
                ps[name] = fit_predict(past, targets, ("offset", "joint", ridge, .25))
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past], "target_ids": ids})
            for j, id_ in enumerate(ids):
                r = before[id_]
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for n, p in ps.items():
                    arms[n] = p[j]
                    arms[n+"_incumbent50"] = (.5*np.array(p[j])+.5*best).tolist()
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print(day, len(rows), "causal local trend folds complete", flush=True)
    assert len(rows) == 258
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, value in (("features_by_q", features), ("predictions", rows), ("folds", folds),
                     ("summary", summary), ("specs", SPECS)):
        (output/(n+".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2))
    paths = [raw_source/"raw.json", source/"features.json", incumbent/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_joint_markets.py"]
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2))
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"], reverse=True)[:6],
                     indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("raw-source", "source", "incumbent", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(Path(a.raw_source).resolve(), Path(a.source).resolve(),
        Path(a.incumbent).resolve(), Path(a.output).resolve())
