"""检验历史射门比赛状态与机会创造路径的变化，排除进球同分钟歧义。"""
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
from scripts.research_change_shots import normalize
from scripts.research_change_opponent_style import fit_predict
from scripts.research_change_direction import summarize
from scripts.research_change_compact import draw_design
from scripts.research_change_shot_draw import fit_predict as draw_fit, SPECS as DRAW_SPECS

NAMES = ["balanced_shot_share", "balanced_mean_xg", "leading_shot_share",
         "trailing_shot_share", "leading_mean_xg", "trailing_mean_xg",
         "transition_xg_share", "throughball_xg_share", "cross_xg_share",
         "rebound_xg_share", "long_shot_share", "pre_first_goal_xg_rate",
         "pre_first_goal_shot_rate", "event_quality"]
DEFAULTS = np.array([.5, .1, .2, .3, .1, .1, .15, .05, .15, .05, .3, 1.3, 10., 0.])
SPECS = {"state_linear003": ("linear", .003, .25),
         "state_linear03": ("linear", .03, .25),
         "state_rbf1": ("rbf", 1., .25),
         "state_boost": ("boost", 15., .25)}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_weight": .25, "previously_inspected_cohort": True, "untouched_holdout": False,
          "production_activation": False, "scope": "posthoc_research",
          "goal_state": "strictly_prior_goal_minutes_omit_goal_minute_attempts",
          "pre_first_goal": "rate_per90_minimum15_minutes",
          "missing_xg": "null_mask_prior_finite_history_only"}


def leaves(row, doc):
    doc, _ = normalize(doc)
    goals = []
    for s, key in enumerate(("h", "a")):
        for event in doc["shots"][key]:
            if event["result"] in ("Goal", "OwnGoal"):
                goals.append((int(event["minute"]), 1-s if event["result"] == "OwnGoal" else s))
    goal_minutes = {minute for minute, _ in goals}
    first = min(goal_minutes) if goals else 90
    result = []
    for side, key in enumerate(("h", "a")):
        attempts = [s for s in doc["shots"][key] if s["result"] != "OwnGoal"]
        classified = defaultdict(list)
        for event in attempts:
            minute = int(event["minute"])
            if minute in goal_minutes:
                continue
            scores = [sum(team == s and at < minute for at, team in goals) for s in (0, 1)]
            state = "balanced" if scores[side] == scores[1-side] else (
                "leading" if scores[side] > scores[1-side] else "trailing")
            classified[state].append(float(event["xG"]))
        total = sum(map(len, classified.values()))
        xg = sum(float(s["xG"]) for s in attempts)
        def share(state):
            return len(classified[state])/total if total else 0.
        def mean(state):
            return np.mean(classified[state]) if classified[state] else .1
        def action(actions):
            return sum(float(s["xG"]) for s in attempts if s["lastAction"] in actions)/xg if xg else 0.
        before = [s for s in attempts if int(s["minute"]) < first]
        vector = [share("balanced"), mean("balanced"), share("leading"), share("trailing"),
                  mean("leading"), mean("trailing"),
                  action({"BallRecovery", "Interception", "Tackle", "TakeOn"}),
                  action({"Throughball"}), action({"Cross", "HeadPass"}),
                  action({"Rebound"}), sum(float(s["X"]) < .83 for s in attempts)/max(1, len(attempts)),
                  sum(float(s["xG"]) for s in before)*90/max(15, first),
                  len(before)*90/max(15, first), row["shot_statistics"][side][-1]]
        if not vector[-1]:
            for j in (1, 4, 5, 6, 7, 8, 9, 11):
                vector[j] = None
        result.append(vector)
    return result


def build_features(raw, existing, capture):
    history = defaultdict(list)
    leaves_index = {}
    for q in sorted(raw, key=lambda r: (r["date"], r["id"])):
        leaves_index[q["id"]] = leaves(q, json.loads(
            (capture/(q["id"].split(":")[-1]+".raw")).read_bytes()))
        for s, team in enumerate((q["home_id"], q["away_id"])):
            history[q["league"], team].append((q, s))
    out = []
    for r in existing:
        gap = 2 if r["season"] == "2025" else 1
        states, deps = [], set()
        for side, team in enumerate((r["home_id"], r["away_id"])):
            tail = [(q, s) for q, s in history[r["league"], team]
                    if (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap][-16:]
            v = np.array([leaves_index[q["id"]][s]+leaves_index[q["id"]][1-s]
                          for q, s in tail], dtype=float)
            counts = np.isfinite(v).sum(axis=0)
            base = np.divide(np.nansum(v, axis=0), counts,
                             out=np.tile(DEFAULTS, 2), where=counts > 0)
            recent = (np.nansum(v[-3:], axis=0)+3*base)/(
                np.isfinite(v[-3:]).sum(axis=0)+3)
            venue = v[[s == side for _, s in tail]]
            venue_level = (np.nansum(venue, axis=0)+3*base)/(
                np.isfinite(venue).sum(axis=0)+3)
            states.append(np.r_[base, recent-base, venue_level-base])
            deps.update(q["id"] for q, _ in tail)
        h, a = states
        extra = np.r_[h-a, (h[:2*len(NAMES)]+a[:2*len(NAMES)])/2]
        assert np.isfinite(extra).all()
        out.append({**r, "game_state_features": extra.tolist(),
                    "game_state_dependency_ids": sorted(deps)})
    return out, leaves_index


def run(capture, source, output):
    capture, source, output = map(lambda p: Path(p).resolve(), (capture, source, output))
    assert output.parent.is_dir() and not output.exists()
    paths = [capture/"enriched_raw.json", source/"features.json", source/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_shots.py",
             ROOT/"scripts/research_change_opponent_style.py",
             ROOT/"scripts/research_change_shot_draw.py", ROOT/"scripts/research_change_compact.py"]
    raw, old, before = [json.loads(p.read_text()) for p in paths[:3]]
    features, statistics = build_features(raw, old, capture)
    fi = {r["id"]: r for r in features}
    assert len(raw) == 2156 and len(features) == 1867 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            def adapt(r):
                return {**r, "style_features": r["style_features"]+r["game_state_features"]}
            ps = {n: fit_predict([adapt(r) for r in past],
                                [adapt(fi[r["id"]]) for r in targets], spec)
                  for n, spec in SPECS.items()}
            def symmetric(r):
                v = r["game_state_features"]
                # Shot draw design already applies absolute value to its first
                # 78 fields; making the whole paired block absolute beforehand
                # preserves symmetry independent of the alternate field count.
                return {**r, "shot_features": np.abs(v[:6*len(NAMES)]).tolist()+v[6*len(NAMES):]}
            ds = draw_fit([symmetric(r) for r in past],
                          [symmetric(fi[r["id"]]) for r in targets], DRAW_SPECS["shot_draw_linear03"])
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                best = r["arms"]["style_linear03_blend50_draw"]
                arms = {"market": r["arms"]["market"], "round13_best": best}
                for n, values in ps.items():
                    arms[n] = values[j]
                    for weight in (.25, .5):
                        p = (1-weight)*np.array(arms["market"])+weight*np.array(values[j])
                        name = n+"_blend"+str(int(weight*100))
                        arms[name] = p.tolist()
                        cond = p[[0, 2]]/p[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                for mode in ("native", "blend"):
                    pd = float(ds[j]) if mode == "native" else .5*float(ds[j])+.5*best[1]
                    cond = np.array(best)[[0, 2]]
                    cond /= cond.sum()
                    arms["state_draw_"+mode] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "game state opportunity folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, data in (("features", features), ("statistics", statistics), ("predictions", rows),
                    ("folds", folds), ("summary", summary), ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True)[:5], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("capture", "source", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.source, a.output)
