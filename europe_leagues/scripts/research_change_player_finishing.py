"""原生射手与完整出场门将历史非点球转化率变化研究。"""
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

SPECS = {"finishing_linear003": ("linear", .003, .25),
         "finishing_linear03": ("linear", .03, .25),
         "finishing_boost": ("boost", 15., .25)}
POLICY = {"league_independent": True, "same_beijing_day_exclusive": True,
          "old_gap_days": 2, "new_gap_days": 1, "old_weight": .25,
          "conversion_prior_xg": 20., "recent_prior_appearances": 3.,
          "goalkeeper_attribution": "sole_native_GK_with_at_least_90_minutes",
          "unknown_goalkeeper": "neutral_prior_with_coverage_mask",
          "target_players_consumed": False, "production_activation": False,
          "scope": "posthoc_research_not_online_acceptance",
          "previously_inspected_cohort": True, "untouched_holdout": False}


def leaves(doc, side, available):
    key, other = ("h", "a")[side], ("a", "h")[side]
    stats = defaultdict(lambda: np.zeros(3))
    opposing = np.zeros(3)
    for shot in doc["shots"][key]:
        if shot["result"] == "OwnGoal" or shot["situation"] == "Penalty" or not available:
            continue
        x = float(shot["xG"])
        stats[str(shot["player_id"])] += [x, float(shot["result"] == "Goal"), x*(1-x)]
    for shot in doc["shots"][other]:
        if shot["result"] == "OwnGoal" or shot["situation"] == "Penalty":
            continue
        x = float(shot["xG"])
        opposing += [x, float(shot["result"] == "Goal"), x*(1-x)]
    keepers = [p for p in doc["rosters"][key].values() if p["position"] == "GK"]
    keeper = str(keepers[0]["player_id"]) if len(keepers) == 1 and float(
        keepers[0]["time"]) >= 90 else None
    return {"shooters": dict(stats), "keeper": keeper, "against": opposing,
            "available": bool(available)}


def team_vector(tail, attackers, keepers):
    observations = []
    for q, s, leaf in tail:
        xs = sum(v[0] for v in leaf["shooters"].values())
        adjusted, variance = 0., 0.
        for pid, v in leaf["shooters"].items():
            xg, goals, _ = attackers.get(pid, np.zeros(3))
            factor = (goals+20)/(xg+20)
            adjusted += v[0]*factor
            variance += v[0]*v[0]/(xg+20)
        keeper = leaf["keeper"]
        known = keeper is not None and bool(q["shot_statistics"][1-s][-1])
        xg, goals, _ = keepers.get(keeper, np.zeros(3)) if known else np.zeros(3)
        keeper_factor = (goals+20)/(xg+20)
        observations.append([xs, adjusted, adjusted-xs, variance, keeper_factor-1,
                             float(known), float(leaf["available"])])
    v = np.array(observations)
    # Missing attacking event data has a neutral estimate and an explicit mask.
    valid = v[:, 6] > 0
    base = np.zeros(7)
    if valid.any():
        base[:4] = v[valid, :4].mean(axis=0)
    valid_keeper = v[:, 5] > 0
    if valid_keeper.any():
        base[4] = v[valid_keeper, 4].mean()
    base[5:] = v[:, 5:].mean(axis=0)
    recent = np.zeros(7)
    for c in range(7):
        known = valid[-3:] if c < 4 else valid_keeper[-3:] if c == 4 else np.ones(
            len(v[-3:]), dtype=bool)
        values = v[-3:, c][known]
        recent[c] = (values.sum()+3*base[c])/(len(values)+3)-base[c]
    return np.r_[base, recent]


def build_features(raw, source, capture):
    history = defaultdict(list)
    for q in sorted(raw, key=lambda r: (r["date"], r["id"])):
        doc = normalize(json.loads((capture/(q["id"].split(":")[-1]+".raw")).read_bytes()))[0]
        for s, team in enumerate((q["home_id"], q["away_id"])):
            leaf = leaves(doc, s, bool(q["shot_statistics"][s][-1]))
            history[q["league"], team].append((q, s, leaf))
    out = []
    for r in source:
        gap = 2 if r["season"] == "2025" else 1
        eligible = [(q, s, leaf) for (league, _), rows in history.items()
                    if league == r["league"] for q, s, leaf in rows
                    if (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap]
        attackers, keepers = defaultdict(lambda: np.zeros(3)), defaultdict(lambda: np.zeros(3))
        deps = set()
        for q, s, leaf in eligible:
            deps.add(q["id"])
            for pid, v in leaf["shooters"].items():
                attackers[pid] += v
            if leaf["keeper"] is not None and q["shot_statistics"][1-s][-1]:
                keepers[leaf["keeper"]] += leaf["against"]
        parts = []
        for team in (r["home_id"], r["away_id"]):
            tail = [(q, s, leaf) for q, s, leaf in history[r["league"], team]
                    if q["id"] in deps][-16:]
            assert tail
            parts.append(team_vector(tail, attackers, keepers))
        h, a = parts
        matchup = [h[1]*(1+a[4]), a[1]*(1+h[4]),
                   (h[1]+h[8])*(1+a[4]+a[11]),
                   (a[1]+a[8])*(1+h[4]+h[11])]
        extra = np.r_[h-a, (h[:7]+a[:7])/2, matchup]
        assert np.isfinite(extra).all()
        out.append({**r, "finishing_features": extra.tolist(),
                    "finishing_dependency_ids": sorted(deps)})
    return out


def adapt(r):
    return {**r, "style_features": r["style_features"]+r["finishing_features"]}


def run(capture, source, output):
    capture, source, output = map(lambda p: Path(p).resolve(), (capture, source, output))
    assert output.parent.is_dir() and not output.exists()
    paths = [capture/"enriched_raw.json", source/"features.json", source/"predictions.json",
             capture/"capture_audit.json", Path(__file__),
             ROOT/"scripts/research_change_shots.py", ROOT/"scripts/research_change_opponent_style.py",
             ROOT/"scripts/research_change_compact.py", ROOT/"scripts/research_change_direction.py"]
    raw, old, before, audit = [json.loads(p.read_text()) for p in paths[:4]]
    assert len(raw) == audit["complete"] == 2156 and not audit["failed"]
    features = build_features(raw, old, capture)
    fi = {r["id"]: r for r in features}
    assert len(features) == 1867 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            probs = {n: fit_predict([adapt(r) for r in past],
                     [adapt(fi[r["id"]]) for r in targets], spec) for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                best = r["arms"]["style_linear03_blend50_draw"]
                arms = {"market": r["arms"]["market"], "round13_best": best}
                for n, p in probs.items():
                    arms[n] = p[j]
                    for w in (.25, .5):
                        q = (1-w)*np.array(arms["market"])+w*np.array(p[j])
                        name = n+"_blend"+str(int(w*100))
                        arms[name] = q.tolist()
                        cond = q[[0, 2]]/q[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "player finishing folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY}
    for n, data in (("features", features), ("predictions", rows), ("folds", folds),
                    ("summary", summary), ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                           reverse=True)[:5], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("capture", "source", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.source, a.output)
