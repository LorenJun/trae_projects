"""历史球队相对真实盘口预期的超额表现与变化，仅消费更早日期。"""
import argparse
from collections import defaultdict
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

POLICY = {"scope": "postmatch_refetch_research", "production_activation": False,
          "same_beijing_day_exclusive": True, "league_independent": True,
          "old_gap_days": 2, "new_gap_days": 1,
          "history_window": 20, "recent_window": 3, "prior_matches": 5,
          "untouched_holdout": False, "previously_inspected_cohort": True,
          "line_anchor_not_claimed_as_expected_goals": True}
SPECS = {f"expectation_r{ridge}_w{weight}": ("offset", "joint", ridge, weight)
         for ridge in (.3, 1., 3.) for weight in (.25, 1.)}
SPECS.update({"expectation_linear01": ("linear", "joint", .01, .25),
              "expectation_tree4": ("tree", "joint", 4, .25)})


def observation(r, side):
    p = np.array(r["arms"]["market"])
    if side:
        p = p[::-1]
    truth = np.eye(3)[r["label"]]
    if side:
        truth = truth[::-1]
    residual = truth-p
    goals = r["goals"][side]-r["goals"][1-side]
    # Asian line is a pricing anchor, never presented as a fitted goals expectation.
    ah = r["market_features"][6]*(-1 if side else 1)
    ou = r["market_features"][8]
    return np.r_[residual, 3*residual[0]+residual[1],
                 goals+ah, sum(r["goals"])-ou, residual[0]*(1-p[0])]


def vector(values):
    if not values:
        return np.zeros(30)
    v = np.array(values[-20:])
    known = np.isfinite(v)
    safe = np.where(known, v, 0)
    n = len(v)
    mean = safe.sum(axis=0)/(known.sum(axis=0)+5)
    recent = safe[-3:].sum(axis=0)/(known[-3:].sum(axis=0)+3)
    ew = np.power(.8, np.arange(n-1, -1, -1))[:, None]
    longw = np.power(.96, np.arange(n-1, -1, -1))[:, None]
    short = (safe*ew).sum(axis=0)/((known*ew).sum(axis=0)+3)
    long = (safe*longw).sum(axis=0)/((known*longw).sum(axis=0)+3)
    volatility = np.sqrt((safe**2).sum(axis=0)/(known.sum(axis=0)+5))
    return np.r_[mean, recent-mean, short-long, volatility, n/20, known.mean()]


def build_features(rows):
    history = defaultdict(list)
    for r in rows:
        for side, team in enumerate((r["home_id"], r["away_id"])):
            history[r["league"], team].append((r, side))
    output = []
    for r in rows:
        parts, deps = [], set()
        for team in (r["home_id"], r["away_id"]):
            past = sorted([(q, s) for q, s in history[r["league"], team]
                           if (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >=
                           (2 if r["season"] == "2025" else 1)],
                          key=lambda item: (item[0]["date"], item[0]["id"]))[-20:]
            parts.append(vector([observation(q, s) for q, s in past]))
            deps.update(q["id"] for q, _ in past)
        h, a = parts
        v = np.r_[h-a, (h+a)/2]
        output.append({**r, "style_features": r["style_features"]+v.tolist(),
                       "expectation_features": v.tolist(), "expectation_dependency_ids": sorted(deps)})
    return output


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    paths = [source/"features.json", source/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_joint_markets.py",
             ROOT/"scripts/research_change_compact.py"]
    original, before = [json.loads(p.read_text()) for p in paths[:2]]
    features = build_features(original)
    fi = {r["id"]: r for r in features}
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            probs = {n: fit_predict(past, [fi[r["id"]] for r in targets], s)
                     for n, s in SPECS.items()}
            folds.append({"league": league, "date": day, "training_ids": [r["id"] for r in past]})
            for j, r in enumerate(targets):
                best = r["arms"]["round13_best"]
                arms = {"market": r["arms"]["market"], "round13_best": best}
                for n, ps in probs.items():
                    arms[n] = ps[j]
                    arms[n+"_blend50"] = (.5*np.array(ps[j])+.5*np.array(arms["market"])).tolist()
                    conditional = np.array(ps[j])[[0, 2]]/sum(np.array(ps[j])[[0, 2]])
                    arms[n+"_old_draw"] = [(1-best[1])*conditional[0], best[1],
                                           (1-best[1])*conditional[1]]
                    conditional = np.array(best)[[0, 2]]/sum(np.array(best)[[0, 2]])
                    pd = ps[j][1]
                    arms[n+"_old_direction"] = [(1-pd)*conditional[0], pd, (1-pd)*conditional[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "expectation change folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, d in (("features", features), ("predictions", rows), ("folds", folds),
                 ("summary", summary), ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(d, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(),
                           key=lambda item: item[1]["hits"], reverse=True)[:5], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.source, a.output)
