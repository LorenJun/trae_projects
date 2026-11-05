"""联赛独立变化特征研究：固定完整队列、逐日扩展、留存全部对照。"""
import argparse
from collections import defaultdict
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import sys

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from scripts.research_market_direction_residual import metrics

POLICY = {
    "schema": "change_direction_research_v1",
    "old_weight": .25, "same_beijing_day_exclusive": True,
    "old_minimum_gap_days": 2, "league_independent": True,
    "minimum_team_history": 3, "recent_window": 3, "slope_window": 6,
    "recent_prior_games": 3, "seed": 731,
    "complete_market_denominator": 258, "training_feature_denominator": 1390,
    "production_activation": False, "untouched_holdout": False,
    "previously_inspected_cohort": True,
    "scope": "posthoc_research_not_online_prematch_acceptance",
    "adaptive_selection": "prior_days_only_minimum_20_league_predictions",
}
BASE_NAMES = [
    "xgf_level", "xga_level", "gf_level", "ga_level",
    "xgf_recent_change", "xga_recent_change", "gf_recent_change", "ga_recent_change",
    "xgd_slope", "gd_slope", "xgf_volatility", "xga_volatility",
    "attack_conversion", "defense_conversion", "attack_conversion_change",
    "defense_conversion_change", "venue_xgf_delta", "venue_xga_delta",
    "rest_days", "recent_points", "recent_draw_rate", "recent_low_pace_rate",
]
FEATURE_NAMES = (
    ["direction_"+str(j) for j in range(12)]
    + ["opponent_"+str(j) for j in range(4)]
    + ["home_"+n for n in BASE_NAMES] + ["away_"+n for n in BASE_NAMES]
    + ["difference_"+n for n in BASE_NAMES]
    + ["expected_pace", "expected_gap", "absolute_gap",
       "joint_attack_change", "joint_defense_change", "absolute_trend_gap"]
)
SPECS = {
    "change_linear": {"kind": "linear", "C": .06, "features": "all"},
    "change_sparse": {"kind": "linear", "C": .006, "features": "all"},
    "change_boost": {"kind": "boost", "iterations": 90, "leaves": 4, "l2": 10.},
    "change_forest": {"kind": "forest", "trees": 180, "leaf": 20},
    "change_extra": {"kind": "extra", "trees": 180, "leaf": 20},
}


def team_state(history, team, venue, day):
    observations = []
    for r in history:
        if team not in (r["home_id"], r["away_id"]):
            continue
        side = int(r["away_id"] == team)
        xgf, xga = r["xg"][side], r["xg"][1-side]
        gf, ga = r["goals"][side], r["goals"][1-side]
        observations.append((r["date"], side, xgf, xga, gf, ga))
    observations.sort(key=lambda x: x[0])
    values = np.array([o[2:] for o in observations], dtype=float)
    level = values.mean(axis=0)
    recent = values[-3:]
    # Shrink short-window variation toward the preceding window, not toward
    # the target outcome. Overlapping level estimates are allowed past data.
    previous = values[:-3].mean(axis=0) if len(values) > 3 else level
    change = (recent.sum(axis=0)+3*previous)/(len(recent)+3)-previous
    tail = values[-6:]
    slope = []
    for column in (tail[:, 0]-tail[:, 1], tail[:, 2]-tail[:, 3]):
        clock = np.arange(len(column), dtype=float)
        slope.append(float(np.dot(clock-clock.mean(), column-column.mean())/
                           max(1., np.sum((clock-clock.mean())**2))))
    attack_conversion = (values[:, 2].sum()+3)/(values[:, 0].sum()+3)
    defense_conversion = (values[:, 3].sum()+3)/(values[:, 1].sum()+3)
    recent_attack = (recent[:, 2].sum()+3)/(recent[:, 0].sum()+3)
    recent_defense = (recent[:, 3].sum()+3)/(recent[:, 1].sum()+3)
    venue_rows = np.array([o[2:] for o in observations if o[1] == venue], dtype=float)
    venue_delta = ((venue_rows.sum(axis=0)+3*level)/(len(venue_rows)+3)-level
                   if len(venue_rows) else np.zeros(4))
    rest = min(21, (date.fromisoformat(day)-date.fromisoformat(observations[-1][0])).days)
    points = np.where(recent[:, 2] > recent[:, 3], 3.,
                      np.where(recent[:, 2] == recent[:, 3], 1., 0.)).mean()
    result = [*level, *change, *slope, *tail[:, :2].std(axis=0),
              attack_conversion, defense_conversion,
              recent_attack-attack_conversion, recent_defense-defense_conversion,
              *venue_delta[:2], rest, points,
              float(np.mean(recent[:, 2] == recent[:, 3])),
              float(np.mean(recent[:, 0]+recent[:, 1] < 2.2))]
    return result, [r["id"] for r in history if team in (r["home_id"], r["away_id"])]


def build_features(raw, ready, opponent):
    indexed = {r["id"]: r for r in opponent}
    result, cache = [], {}
    for r in sorted(ready, key=lambda x: (x["date"], x["league"], x["id"])):
        key = r["league"], r["season"], r["date"]
        if key not in cache:
            gap = 2 if r["season"] == "2025" else 1
            history = [q for q in raw if q["league"] == r["league"] and q["season"] == r["season"]
                       and (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap]
            cache[key] = history
        history = cache[key]
        h, hid = team_state(history, r["home_id"], 0, r["date"])
        a, aid = team_state(history, r["away_id"], 1, r["date"])
        if min(len(hid), len(aid)) < 3:
            raise ValueError("insufficient_team_history:"+r["id"])
        lh, la = (h[0]+a[1])/2, (a[0]+h[1])/2
        extra = [lh+la, lh-la, abs(lh-la), h[4]+a[4], h[5]+a[5],
                 abs((h[4]-h[5])-(a[4]-a[5]))]
        features = [*r["direction_features"], *indexed[r["id"]]["opponent_features"],
                    *h, *a, *[x-y for x, y in zip(h, a)], *extra]
        if len(features) != len(FEATURE_NAMES) or not np.isfinite(features).all():
            raise ValueError("invalid_change_features")
        result.append({**r, "change_features": features, "change_dependency_ids": [hid, aid]})
    return result


def train_predict(past, target, spec):
    X = np.array([r["change_features"] for r in past])
    T = np.array([r["change_features"] for r in target])
    y = np.array([r["label"] for r in past])
    weights = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    kind = spec["kind"]
    if kind == "linear":
        scaler = StandardScaler().fit(X, sample_weight=weights)
        X, T = scaler.transform(X), scaler.transform(T)
        model = LogisticRegression(C=spec["C"], max_iter=350, random_state=731)
    elif kind == "boost":
        model = HistGradientBoostingClassifier(
            max_iter=spec["iterations"], max_leaf_nodes=spec["leaves"],
            min_samples_leaf=25, l2_regularization=spec["l2"], learning_rate=.04,
            early_stopping=False, random_state=731)
    else:
        cls = ExtraTreesClassifier if kind == "extra" else RandomForestClassifier
        model = cls(n_estimators=spec["trees"], min_samples_leaf=spec["leaf"],
                    max_features=.6, max_depth=5, n_jobs=1, random_state=731)
    model.fit(X, y, sample_weight=weights)
    output = np.full((len(target), 3), 1e-12)
    output[:, model.classes_] = model.predict_proba(T)
    output /= output.sum(axis=1, keepdims=True)
    return output.tolist()


def summarize(predictions, arms):
    return {
        "overall": {a: metrics(predictions, a) for a in arms},
        "by_league": {l: {a: metrics([r for r in predictions if r["league"] == l], a)
                         for a in arms} for l in sorted({r["league"] for r in predictions})},
        "by_month": {m: {a: metrics([r for r in predictions if r["date"][:7] == m], a)
                        for a in arms} for m in sorted({r["date"][:7] for r in predictions})},
    }


def run(source, opponent, output):
    source, opponent, output = map(lambda p: Path(p).resolve(), (source, opponent, output))
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    paths = [source/"training/raw_rows.json", source/"training/training_rows.json",
             source/"verified/predictions.json", opponent/"features.json", Path(__file__),
             ROOT/"scripts/research_market_direction_residual.py"]
    raw, ready, market, opp = [json.loads(p.read_text()) for p in paths[:4]]
    market = [r for r in market if r["market_passed"]]
    features = build_features(raw, ready, opp)
    if len(features) != 1390 or len(market) != 258:
        raise ValueError("denominator_changed")
    indexed = {r["id"]: r for r in features}
    output.mkdir()
    (output/"features.json").write_text(json.dumps(features, ensure_ascii=False)+"\n")
    (output/"policy.json").write_text(json.dumps(
        {"policy": POLICY, "specs": SPECS, "feature_names": FEATURE_NAMES}, indent=2)+"\n")
    predictions, folds = [], []
    arm_names = ["market", "native_model", *SPECS]
    arm_names += [n+"_blend25" for n in SPECS] + [n+"_blend50" for n in SPECS]
    prior = defaultdict(list)
    for day in sorted({r["date"] for r in market}):
        today_rows = []
        for league in sorted({r["league"] for r in market if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in market if r["date"] == day and r["league"] == league]
            ft = [indexed[r["id"]] for r in targets]
            probs = {name: train_predict(past, ft, spec) for name, spec in SPECS.items()}
            # All arm decisions are evaluated on earlier out-of-fold predictions.
            # A league with insufficient observations retains the market baseline.
            selected = "market"
            if len(prior[league]) >= 20:
                selected = max(arm_names, key=lambda a: (
                    sum(np.argmax(r["arms"][a]) == r["label"] for r in prior[league]),
                    -sum(-np.log(max(1e-12, r["arms"][a][r["label"]])) for r in prior[league])))
            folds.append({"league": league, "date": day, "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past),
                          "selected_arm": selected, "selection_ids": [r["id"] for r in prior[league]]})
            for j, row in enumerate(targets):
                mp = row["market_binding"]["market_prob"]
                arms = {"market": mp, "native_model": row["probabilities"]["stronger_ridge"]}
                for name in SPECS:
                    p = probs[name][j]
                    arms[name] = p
                    for weight in (.25, .5):
                        arms[name+"_blend"+str(int(weight*100))] = [
                            (1-weight)*m+weight*v for m, v in zip(mp, p)]
                arms["adaptive_prior_day"] = arms[selected]
                today_rows.append({**{k: row[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")},
                    "selected_arm": selected, "arms": arms})
        predictions.extend(today_rows)
        for row in today_rows:
            prior[row["league"]].append(row)
        running = summarize(predictions, ["market", *SPECS, "adaptive_prior_day"])["overall"]
        print(day, len(predictions), {n: r["hits"] for n, r in running.items()}, flush=True)
    summary = {**summarize(predictions, arm_names+["adaptive_prior_day"]), "policy": POLICY,
               "raw_rows": len(raw), "feature_rows": len(features), "market_rows": len(market)}
    for name, data in (("predictions", predictions), ("folds", folds), ("summary", summary)):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(summary["overall"], ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--opponent", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    run(args.source, args.opponent, args.output)
