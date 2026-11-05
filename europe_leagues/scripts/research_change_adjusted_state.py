"""对手校正短期变化和逐日动态实力；固定三盘队列的研究候选。"""
import argparse
from collections import defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, train_predict, summarize
from scripts.research_opponent_direction import strengths, poisson

POLICY = {
    "schema": "adjusted_change_state_v1", "league_independent": True,
    "same_beijing_day_exclusive": True, "old_gap_days": 2, "old_weight": .25,
    "recent_games": 3, "recent_prior_games": 3, "elo_k": 32.,
    "elo_home_advantage": 60., "elo_scale": 400.,
    "elo_updates": "simultaneous_within_beijing_day",
    "production_activation": False, "previously_inspected_cohort": True,
    "untouched_holdout": False, "scope": "posthoc_research",
}
SPECS = {
    "adjusted_linear": {"kind": "linear", "C": .03},
    "adjusted_sparse": {"kind": "linear", "C": .003},
    "adjusted_boost": {"kind": "boost", "iterations": 90, "leaves": 4, "l2": 10.},
    "adjusted_forest": {"kind": "forest", "trees": 180, "leaf": 20},
}
TEAM_NAMES = [
    "attack", "defense", "adjusted_attack_change", "adjusted_defense_change",
    "adjusted_attack_slope", "adjusted_defense_slope", "recent_attack",
    "recent_defense", "venue_attack_change", "venue_defense_change",
    "conversion_change", "conceded_conversion_change", "goal_elo", "xg_elo",
    "goal_elo_last3_change", "xg_elo_last3_change",
]
FEATURE_NAMES = (
    ["home_"+n for n in TEAM_NAMES]+["away_"+n for n in TEAM_NAMES]
    +["difference_"+n for n in TEAM_NAMES]
    +["lambda_home", "lambda_away", "lambda_gap", "lambda_total",
      "recent_lambda_home", "recent_lambda_away", "recent_lambda_gap",
      "recent_lambda_total", "goal_rating_gap", "xg_rating_gap",
      "recent_conversion_gap", "recent_defense_conversion_gap"]
)


def elo_history(past):
    ratings = [defaultdict(float), defaultdict(float)]
    trails = defaultdict(list)
    for day in sorted({r["date"] for r in past}):
        delta = [defaultdict(float), defaultdict(float)]
        for r in (r for r in past if r["date"] == day):
            h, a = r["home_id"], r["away_id"]
            for k, measure in enumerate(("goals", "xg")):
                expected = 1/(1+10**(-(ratings[k][h]-ratings[k][a]+60)/400))
                hg, ag = r[measure]
                actual = (float(hg > ag)+.5*float(hg == ag) if k == 0
                          else 1/(1+np.exp(-(hg-ag))))
                change = 32*(actual-expected)
                delta[k][h] += change
                delta[k][a] -= change
        for k in (0, 1):
            for team, change in delta[k].items():
                ratings[k][team] += change
        for team in set(delta[0]) | set(delta[1]):
            trails[team].append([ratings[0][team], ratings[1][team]])
    return ratings, trails


def adjusted_team(past, team, venue, state, ratings, trails):
    base, attack, defense = state
    records = []
    for r in sorted(past, key=lambda r: (r["date"], r["id"])):
        if team not in (r["home_id"], r["away_id"]):
            continue
        side = int(r["away_id"] == team)
        opponent = r[("away_id", "home_id")[side]]
        records.append([
            r["xg"][side]/(base[side]*defense[opponent]),
            r["xg"][1-side]/(base[1-side]*attack[opponent]),
            r["goals"][side], r["goals"][1-side],
            r["xg"][side], r["xg"][1-side], side,
        ])
    values = np.array(records)
    recent = values[-3:]
    prior = values[:-3].mean(axis=0) if len(values) > 3 else values.mean(axis=0)
    change = (recent.sum(axis=0)+3*prior)/(len(recent)+3)-prior
    smoothed = (recent[:, :2].sum(axis=0)+3*np.array([attack[team], defense[team]]))/6
    tail = values[-6:, :2]
    clock = np.arange(len(tail), dtype=float)
    slopes = (clock-clock.mean())@(tail-tail.mean(axis=0))/max(1., ((clock-clock.mean())**2).sum())
    v = values[values[:, 6] == venue]
    venue_change = (v[:, :2].sum(axis=0)+3*values[:, :2].mean(axis=0))/(len(v)+3)-values[:, :2].mean(axis=0)
    conversion = (values[:, 2:4].sum(axis=0)+3)/(values[:, 4:6].sum(axis=0)+3)
    recent_conversion = (recent[:, 2:4].sum(axis=0)+3)/(recent[:, 4:6].sum(axis=0)+3)
    trail = trails[team]
    rating_change = np.array(trail[-1])-np.array(trail[max(0, len(trail)-4)])
    return [
        attack[team], defense[team], *change[:2], *slopes, *smoothed,
        *venue_change, *(recent_conversion-conversion),
        ratings[0][team]/400, ratings[1][team]/400, *(rating_change/400),
    ]


def build_features(raw, ready):
    cache, result = {}, []
    for r in sorted(ready, key=lambda r: (r["date"], r["league"], r["id"])):
        key = r["league"], r["season"], r["date"]
        if key not in cache:
            gap = 2 if r["season"] == "2025" else 1
            past = [q for q in raw if q["league"] == r["league"] and q["season"] == r["season"]
                    and (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap]
            cache[key] = past, strengths(past, r["date"]), elo_history(past)
        past, state, (ratings, trails) = cache[key]
        h = adjusted_team(past, r["home_id"], 0, state, ratings, trails)
        a = adjusted_team(past, r["away_id"], 1, state, ratings, trails)
        base = state[0]
        lh, la = base[0]*h[0]*a[1], base[1]*a[0]*h[1]
        rh, ra = base[0]*h[6]*a[7], base[1]*a[6]*h[7]
        features = [*h, *a, *[x-y for x, y in zip(h, a)],
                    lh, la, lh-la, lh+la, rh, ra, rh-ra, rh+ra,
                    h[12]-a[12]+.15, h[13]-a[13]+.15, h[10]-a[10], h[11]-a[11]]
        if len(features) != len(FEATURE_NAMES) or not np.isfinite(features).all():
            raise ValueError("invalid_adjusted_state:"+r["id"])
        result.append({**r, "change_features": features,
                       "adjusted_dependency_ids": [q["id"] for q in past],
                       "recent_poisson": poisson([max(.15, min(5, rh)), max(.15, min(5, ra))])})
    return result


def run(source, round3, output):
    source, round3, output = map(lambda p: Path(p).resolve(), (source, round3, output))
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    paths = [source/"training/raw_rows.json", source/"training/training_rows.json",
             round3/"predictions.json", Path(__file__),
             ROOT/"scripts/research_opponent_direction.py",
             ROOT/"scripts/research_change_direction.py"]
    raw, ready, previous = [json.loads(p.read_text()) for p in paths[:3]]
    features = build_features(raw, ready)
    indexed = {r["id"]: r for r in features}
    if len(features) != 1390 or len(previous) != 258:
        raise ValueError("denominator_changed")
    output.mkdir()
    predictions, folds = [], []
    for day in sorted({r["date"] for r in previous}):
        for league in sorted({r["league"] for r in previous if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in previous if r["date"] == day and r["league"] == league]
            ft = [indexed[r["id"]] for r in targets]
            probs = {name: train_predict(past, ft, spec) for name, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, row in enumerate(targets):
                arms = {"market": row["arms"]["market"]}
                # Preserve the previous best as a fixed comparator.
                arms["round3_composite"] = row["arms"]["direction_draw_composite"]
                arms["recent_poisson"] = ft[j]["recent_poisson"]
                for name, ps in probs.items():
                    arms[name] = ps[j]
                    for w in (.15, .3, .5):
                        arms[name+"_blend"+str(int(w*100))] = (
                            (1-w)*np.array(arms["market"])+w*np.array(ps[j])).tolist()
                predictions.append({**{k: row[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(predictions), "adjusted-state folds completed", flush=True)
    summary = {**summarize(predictions, list(predictions[0]["arms"])), "policy": POLICY,
               "feature_rows": len(features), "market_rows": len(predictions)}
    for name, data in (("features", features), ("predictions", predictions),
                       ("folds", folds), ("summary", summary),
                       ("policy", {"policy": POLICY, "specs": SPECS, "feature_names": FEATURE_NAMES})):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(summary["overall"], indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--round3", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    run(args.source, args.round3, args.output)
