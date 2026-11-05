"""用更早比赛战术统计和阵容连续性构建变化特征，不消费目标首发。"""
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
from scipy.special import expit
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from scripts.research_change_joint_markets import fit_predict
from scripts.research_change_direction import summarize

NAMES = ["possession", "pass_accuracy", "long_pass_fraction", "cross_fraction",
         "passes_per_possession", "shots_per_possession", "on_target_fraction",
         "corner_balance", "tackle_interception_balance", "clearance_balance",
         "foul_balance", "red_card_difference"]
SHAPES = ["defenders_scaled", "forwards_scaled", "three_back_share", "five_back_share"]
TEAM_FEATURE_NAMES = NAMES+[n+"_recent_change" for n in NAMES]+[
    "starter_overlap_mean", "starter_overlap_recent", "formation_change_mean",
    "formation_change_recent", "statistic_coverage", "starter_pair_coverage",
    "window_fraction"]+SHAPES+[n+"_recent_change" for n in SHAPES]
MATCHUP_NAMES = ["possession_shot_pace", "passing_defensive_actions",
    "long_pass_clearances", "crosses_clearances", "shot_volume_accuracy",
    "shot_accuracy_volume", "defensive_actions_possession", "clearances_long_pass",
    "starter_stability_strength", "recent_starter_stability_strength",
    "formation_change_strength_gap", "recent_formation_change_strength_gap",
    "possession_change_strength", "shot_change_strength", "shot_change_total_line",
    "accuracy_change_total_line"]
POLICY = {"scope": "postmatch_refetch_research", "league_independent": True,
          "same_beijing_day_exclusive": True, "old_season_dependency_gap_days": 2,
          "production_activation": False, "untouched_holdout": False,
          "previously_inspected_cohort": True, "target_statistics_consumed": False,
          "target_roster_consumed": False, "missing_history_is_unknown": True,
          "history_window_maximum": 10, "full_market_samples": 258}


def matchup(vector, market):
    """固定战术对位交互：只使用已复算的历史状态。"""
    difference, average = np.array(vector[:39]), np.array(vector[39:])
    gap = market[0]-market[2]
    return [difference[0]*average[5], difference[1]*average[8],
            difference[2]*average[9], difference[3]*average[9],
            difference[5]*average[6], difference[6]*average[5],
            difference[8]*average[0], difference[9]*average[2],
            difference[24]*gap, difference[25]*gap,
            average[26]*abs(gap), average[27]*abs(gap),
            difference[12]*gap, difference[17]*gap,
            average[17]*market[8], average[18]*market[8]]


def stat_vector(mine, other):
    def stat(row, name):
        value = next((s.get("displayValue") for s in row["statistics"] if s["name"] == name), None)
        try:
            return float(str(value).replace("%", "").replace(",", ""))
        except (ValueError, TypeError):
            return float("nan")
    def ratio(a, b):
        return a/b if np.isfinite(a) and np.isfinite(b) and b > 0 else float("nan")
    p = stat(mine, "possessionPct")
    passes = stat(mine, "totalPasses")
    shots = stat(mine, "totalShots")
    return [p/100, ratio(stat(mine, "accuratePasses"), passes),
            ratio(stat(mine, "totalLongBalls"), passes),
            ratio(stat(mine, "totalCrosses"), passes),
            ratio(passes, p)/10, ratio(shots, p),
            ratio(stat(mine, "shotsOnTarget"), shots),
            (stat(mine, "wonCorners")-stat(other, "wonCorners"))/10,
            (stat(mine, "totalTackles")+stat(mine, "interceptions")-
             stat(other, "totalTackles")-stat(other, "interceptions"))/30,
            (stat(mine, "totalClearance")-stat(other, "totalClearance"))/30,
            (stat(mine, "foulsCommitted")-stat(other, "foulsCommitted"))/20,
            stat(mine, "redCards")-stat(other, "redCards")]


def historical_state(past):
    if not past:
        return [float("nan")]*30+[0.]+[float("nan")]*8, []
    matrix = np.array([r["statistics"] for r in past])
    def mean(m):
        result = []
        for col in m.T:
            v = col[np.isfinite(col)]
            result.append(float(v.mean()) if len(v) else float("nan"))
        return np.array(result)
    average = mean(matrix)
    trend = mean(matrix[-3:])-mean(matrix[:-3]) if len(matrix) >= 6 else np.full(12, np.nan)
    continuity, formation_changes = [], []
    for older, newer in zip(past[:-1], past[1:]):
        a, b = set(older["starters"]), set(newer["starters"])
        if len(a) == len(b) == 11:
            continuity.append(len(a&b)/11)
        if older["formation"] and newer["formation"]:
            formation_changes.append(float(older["formation"] != newer["formation"]))
    summary = [np.mean(continuity) if continuity else np.nan,
               np.mean(continuity[-3:]) if continuity else np.nan,
               np.mean(formation_changes) if formation_changes else np.nan,
               np.mean(formation_changes[-3:]) if formation_changes else np.nan,
               float(np.isfinite(matrix).mean()),
               len(continuity)/max(1, len(past)-1), len(past)/10]
    shapes = []
    for r in past:
        try:
            formation = [int(v) for v in r["formation"].split("-")]
            assert sum(formation) == 10 and len(formation) >= 3
            shapes.append([formation[0]/5, formation[-1]/3,
                           float(formation[0] == 3), float(formation[0] == 5)])
        except (ValueError, TypeError, AttributeError, AssertionError):
            shapes.append([np.nan]*4)
    shapes = np.array(shapes)
    def shape_mean(m):
        return np.array([np.mean(c[np.isfinite(c)]) if np.isfinite(c).any() else np.nan
                         for c in m.T])
    shape_average = shape_mean(shapes)
    shape_trend = shape_mean(shapes[-3:])-shape_mean(shapes[:-3]) if len(past) >= 6 else np.full(4, np.nan)
    return np.r_[average, trend, summary, shape_average, shape_trend].tolist(), [r["native_id"] for r in past]


def build(source, capture, output):
    assert output.parent.is_dir() and not output.exists()
    rows = json.loads((source/"features.json").read_text())
    receipts = json.loads((capture/"receipts.json").read_text())
    assert len(rows) == 1433 and len(receipts) == 1433
    assert not json.loads((capture/"failures.json").read_text())
    ri = {r["native_id"]: r for r in receipts}
    observations = []
    for r in rows:
        receipt = ri[r["id"]]
        path = Path(receipt["path"])
        assert hashlib.sha256(path.read_bytes()).hexdigest() == receipt["sha256"]
        data = json.loads(path.read_text())
        teams = data["boxscore"]["teams"]
        roster = {str(x["team"]["id"]): x for x in data.get("rosters", [])}
        for side, mapping in zip(("home", "away"), receipt["mapping"]):
            mine = next(t for t in teams if str(t["team"]["id"]) == mapping["espn_id"])
            other = next(t for t in teams if str(t["team"]["id"]) != mapping["espn_id"])
            line = roster.get(mapping["espn_id"], {})
            observations.append({"native_id": r["id"], "date": r["date"], "league": r["league"],
                "native_team_id": str(r[side+"_id"]), "statistics": stat_vector(mine, other),
                "starters": [str(p["athlete"]["id"]) for p in line.get("roster", []) if p.get("starter") is True],
                "formation": line.get("formation"), "receipt": str(path)})
    enriched, dependencies = [], []
    for r in rows:
        parts, ids = [], []
        for side in ("home", "away"):
            past = [q for q in observations if q["league"] == r["league"] and
                    q["native_team_id"] == str(r[side+"_id"]) and
                    (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >=
                    (2 if r["season"] == "2025" else 1)]
            past.sort(key=lambda q: (q["date"], q["native_id"]))
            vector, deps = historical_state(past[-10:])
            parts.append(np.array(vector))
            ids.append(deps)
        v = np.r_[parts[0]-parts[1], (parts[0]+parts[1])/2].tolist()
        assert len(v) == 78
        interaction = matchup(v, r["market_features"])
        enriched.append({**r, "tactical_features": v,
                         "tactical_matchup_features": interaction,
                         "market_features": r["market_features"]+v+interaction})
        dependencies.append({"id": r["id"], "date": r["date"], "history_ids": ids})
    output.mkdir()
    for n, data in (("features", enriched), ("observations", observations),
                    ("dependencies", dependencies), ("policy", POLICY),
                    ("feature_names", [n+"_home_minus_away" for n in TEAM_FEATURE_NAMES]+
                     [n+"_home_away_mean" for n in TEAM_FEATURE_NAMES]+MATCHUP_NAMES)):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2))
    paths = [source/"features.json", capture/"receipts.json", capture/"failures.json", Path(__file__)]
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2))
    print("tactical feature rows", len(enriched), "observations", len(observations), flush=True)


def binary_design(row, draw):
    market, tactical = row["market_features"][:15], row["tactical_features"]
    if draw:
        difference, average = tactical[:39], tactical[39:]
        return [market[1], abs(market[0]-market[2]), abs(market[6]), market[8],
                market[9], market[11], market[14], *[abs(v) for v in difference],
                *average, *row["tactical_matchup_features"]]
    return row["market_features"]


def hierarchy_predict(past, targets, spec):
    ridge, draw_ridge = spec
    results = []
    for draw, strength in ((True, draw_ridge), (False, ridge)):
        train = past if draw else [r for r in past if r["label"] != 1]
        X, T = [np.array([binary_design(r, draw) for r in rs]) for rs in (train, targets)]
        weights = np.array([.25 if r["season"] == "2025" else 1. for r in train])
        imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
        X, T = imputer.fit_transform(X), imputer.transform(T)
        scaler = StandardScaler().fit(X, sample_weight=weights)
        X, T = np.c_[np.ones(len(X)), scaler.transform(X)], np.c_[np.ones(len(T)), scaler.transform(T)]
        weights /= weights.sum()
        y = np.array([r["label"] == (1 if draw else 2) for r in train], dtype=float)
        def offsets(rs):
            p = np.array([r["arms"]["market"] for r in rs])
            return np.log(p[:, 1]/(p[:, 0]+p[:, 2])) if draw else np.log(p[:, 2]/p[:, 0])
        offset, target_offset = offsets(train), offsets(targets)
        def loss(beta):
            z = offset+X@beta
            return (weights@(np.logaddexp(0, z)-y*z)+.5*strength*(beta@beta),
                    X.T@(weights*(expit(z)-y))+strength*beta)
        model = minimize(loss, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B")
        assert model.success
        results.append(expit(target_offset+np.clip(T@model.x, -.75, .75)))
    pd, pa = results
    return np.c_[(1-pd)*(1-pa), pd, (1-pd)*pa].tolist()


def evaluate(source, incumbent, output, feature_source=None, design="multiclass"):
    feature_source = feature_source or output
    features = json.loads((feature_source/"features.json").read_text())
    before = json.loads((source/"predictions.json").read_text())
    prior = {r["id"]: r for r in json.loads((incumbent/"predictions.json").read_text())}
    fi = {r["id"]: r for r in features}
    specs = {f"tactical_{scope}_r{ridge}": ("offset", scope, ridge, .25)
             for scope in ("market", "joint") for ridge in (.3, 3.)}
    if design == "hierarchy":
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        specs = {f"tactical_hierarchy_direction{ridge}_draw{dridge}": (ridge, dridge)
                 for ridge in (.3, 3.) for dridge in (.3, 3.)}
    if design == "compact":
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        selected = [0, 1, 2, 5, 6, 8, 9, 12, 17, 18, 24, 25, 31, 32, 35, 36]
        features = [{**r, "market_features": r["market_features"][:15]+
                     [r["tactical_features"][i] for i in selected]+
                     [r["tactical_features"][i+39] for i in selected]+
                     r["tactical_matchup_features"]} for r in features]
        fi = {r["id"]: r for r in features}
        specs = {f"tactical_compact_r{ridge}": ("offset", "market", ridge, .25)
                 for ridge in (.3, 3.)}
    if design == "kernel":
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        from scripts.research_change_joint_kernel import fit_predict as kernel_predict
        specs = {f"tactical_kernel_{scope}_c{c}": ("rbf", scope, c, .25)
                 for scope in ("market", "joint") for c in (.3, 3.)}
    predictor = hierarchy_predict if design == "hierarchy" else fit_predict
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            calibration = {}
            if design == "kernel":
                fitted = {n: kernel_predict(past, [fi[r["id"]] for r in targets], spec)
                          for n, spec in specs.items()}
                ps = {n: value[0] for n, value in fitted.items()}
                calibration = {n: value[1] for n, value in fitted.items()}
            else:
                ps = {n: predictor(past, [fi[r["id"]] for r in targets], spec) for n, spec in specs.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "calibration": calibration})
            for j, r in enumerate(targets):
                base = np.array(prior[r["id"]]["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": base.tolist()}
                for name, p in ps.items():
                    arms[name] = p[j]
                    arms[name+"_incumbent50"] = ((np.array(p[j])+base)/2).tolist()
                    cond = np.array(p[j])[[0, 2]]/sum(np.array(p[j])[[0, 2]])
                    arms[name+"_incumbent_draw"] = [(1-base[1])*cond[0], base[1], (1-base[1])*cond[1]]
                rows.append({**{k: r[k] for k in ("id", "date", "league", "label", "goals", "home", "away")},
                             "arms": arms})
        print(day, len(rows), "tactical change folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": {**POLICY, "design": design}}
    if design == "kernel":
        summary["policy"].update(calibration="last_8_past_dates_temporal_block_temperature",
                                 temperature_candidates=[.5, 1., 2., 4.])
    for n, data in (("predictions", rows), ("folds", folds), ("summary", summary), ("specs", specs)):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2))
    hp = output/"source_hashes.json"
    hashes = json.loads(hp.read_text()) if hp.exists() else {}
    for path in (source/"predictions.json", incumbent/"predictions.json", ROOT/"scripts/research_change_joint_markets.py",
                 ROOT/"scripts/research_change_compact.py", feature_source/"features.json", Path(__file__)):
        hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    if design == "kernel":
        path = ROOT/"scripts/research_change_joint_kernel.py"
        hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    hp.write_text(json.dumps(hashes, indent=2))
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                           reverse=True)[:6], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--phase", choices=("build", "evaluate"), required=True)
    p.add_argument("--design", choices=("multiclass", "hierarchy", "compact", "kernel"), default="multiclass")
    p.add_argument("--feature-source")
    for n in ("source", "capture", "output", "incumbent"):
        p.add_argument("--"+n)
    a = p.parse_args()
    if a.phase == "build":
        build(Path(a.source).resolve(), Path(a.capture).resolve(), Path(a.output).resolve())
    else:
        evaluate(Path(a.source).resolve(), Path(a.incumbent).resolve(), Path(a.output).resolve(),
                 Path(a.feature_source).resolve() if a.feature_source else None, a.design)
