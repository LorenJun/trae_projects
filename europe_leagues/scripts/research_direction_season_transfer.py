"""五联赛独立完整胜平负学习：旧赛季、方向特征及赛季阶段交互的逐日研究。"""
import argparse
from collections import Counter
from datetime import date
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_draw_season_transfer import load_old, features, dump, sha, metrics
from scripts.research_native_walkforward import LEAGUES, queue

NAMES = ["signed_expected_gap", "expected_total", "absolute_expected_gap",
         "signed_recent_gap_change", "signed_finishing_gap", "mean_log_finishing",
         "recent_low_score_rate", "recent_pace_change", "venue_gap_change",
         "signed_attack_gap", "signed_defense_advantage", "signed_conceding_gap"]
ARMS = ("current_direction", "warm_direction", "warm_phase")
POLICY = {
    "schema": "independent_league_full_hda_phase_v1",
    "primary_arm": "warm_phase", "old_weight": .25, "steps": 180,
    "learning_rate": .15, "ridge": .05, "interaction_ridge": .2,
    "minimum_current_training_rows": 12, "minimum_team_matches": 3,
    "phase_definition": "prior_completed_full_league_fixtures / season_match_count",
    "season_match_counts": {"premier_league": 380, "la_liga": 380, "serie_a": 380,
                            "bundesliga": 306, "ligue_1": 306},
    "phase_interaction_indices": [0, 1, 2, 3, 4],
    "phase_center": .25, "current_season_interaction_indices": [0],
    "old_history_day_gap": 2, "current_history_day_gap": 1,
    "league_interactions": "each_league_has_its_own_intercepts_slopes_and_phase_slopes",
    "training_labels": ["home", "draw", "away"], "class_oversampling": False,
    "market_features": False, "parameter_search": False, "production_activation": False,
    "untouched_holdout": False, "historical_prematch_availability_proven": False,
}


def mean(values):
    return math.fsum(values)/len(values)


def direction_features(row, rows, phase_rows):
    basic = features(row, rows)
    if basic is None:
        return None
    gap = 2 if row["season"] == "2025" else 1
    past = [r for r in rows if r["league"] == row["league"] and r["season"] == row["season"]
            and (date.fromisoformat(row["date"])-date.fromisoformat(r["date"])).days >= gap]
    league = [max(.3, mean([r["xg"][s] for r in past])) for s in (0, 1)]
    states = []
    for venue_side, team in enumerate((row["home_id"], row["away_id"])):
        history = [(r, 0 if r["home_id"] == team else 1) for r in past
                   if team in (r["home_id"], r["away_id"])]
        recent = history[-5:]
        venue = [(r, s) for r, s in history if s == venue_side]
        attack, defense = [mean([r["xg"][s ^ against] for r, s in history])
                           for against in (0, 1)]
        va, vd = [(sum(r["xg"][s ^ against] for r, s in venue)+4*base)/(len(venue)+4)
                  for against, base in enumerate((attack, defense))]
        ra, rd = [(sum(r["xg"][s ^ against] for r, s in recent)+4*base)/(len(recent)+4)
                  for against, base in enumerate((attack, defense))]
        finish, concede = [(sum(r["goals"][s ^ against] for r, s in recent)+8)/
                            (sum(r["xg"][s ^ against] for r, s in recent)+8)
                            for against in (0, 1)]
        states.append([attack, defense, va, vd, ra, rd, finish, concede])
    h, a = states
    expected = [max(.15, min(5., h[2]*a[3]/league[0])),
                max(.15, min(5., a[2]*h[3]/league[1]))]
    recent = [max(.15, h[4]*a[5]/league[0]), max(.15, a[4]*h[5]/league[1])]
    signed = math.log(expected[0]/expected[1])
    general_gap = math.log(max(.15, h[0]*a[1]/league[0])/
                           max(.15, a[0]*h[1]/league[1]))
    vector = [signed, sum(expected), abs(signed), math.log(recent[0]/recent[1])-signed,
              math.log(h[6]/a[6]), math.log(h[6]*a[6])/2, basic["signal_features"][5],
              basic["signal_features"][2], signed-general_gap,
              math.log(max(.15, h[0])/max(.15, a[0])),
              math.log(max(.15, a[1])/max(.15, h[1])), math.log(a[7]/h[7])]
    phase_dependencies = [r["id"] for r in phase_rows if r["league"] == row["league"]
        and r["season"] == row["season"]
        and (date.fromisoformat(row["date"])-date.fromisoformat(r["date"])).days >= gap]
    phase = len(phase_dependencies)/POLICY["season_match_counts"][row["league"]]
    return {**basic, "direction_features": vector, "phase": phase,
            "phase_dependency_ids": phase_dependencies}


def softmax(logits):
    exps = [math.exp(v-max(logits)) for v in logits]
    total = sum(exps)
    return [v/total for v in exps]


def design(row, means, scales, interaction):
    base = [(v-m)/s for v, m, s in zip(row["direction_features"], means, scales)]
    if not interaction:
        return [1.]+base
    phase = row["phase"]-POLICY["phase_center"]
    current = float(row["season"] == "2026")
    return [1.]+base+[phase]+[phase*base[i] for i in POLICY["phase_interaction_indices"]]+[
        current]+[current*base[i] for i in POLICY["current_season_interaction_indices"]]


def fit(train, *, interaction):
    weights = [POLICY["old_weight"] if r["season"] == "2025" else 1. for r in train]
    total = sum(weights)
    means = [sum(w*r["direction_features"][i] for w, r in zip(weights, train))/total
             for i in range(len(NAMES))]
    scales = [max(.1, math.sqrt(sum(w*(r["direction_features"][i]-means[i])**2
              for w, r in zip(weights, train))/total)) for i in range(len(NAMES))]
    xs = [design(r, means, scales, interaction) for r in train]
    count = [sum(w*(r["label"] == k) for w, r in zip(weights, train)) for k in range(3)]
    coefficients = [[math.log((n+1)/(total+3))]+[0.]*(len(xs[0])-1) for n in count]
    penalties = [0.]+[POLICY["ridge"]]*len(NAMES)
    penalties += [POLICY["interaction_ridge"]]*(len(xs[0])-len(penalties))
    samples = [(x, r["label"], w/total) for x, r, w in zip(xs, train, weights)]
    for step in range(POLICY["steps"]):
        grad = [[0.]*len(xs[0]) for _ in range(3)]
        for x, label, w in samples:
            p = softmax([sum(b*v for b, v in zip(beta, x)) for beta in coefficients])
            for k in range(3):
                error = w*(p[k]-int(k == label))
                g = grad[k]
                for j, v in enumerate(x):
                    g[j] += error*v
        rate = POLICY["learning_rate"]/math.sqrt(1+step/60)
        coefficients = [[b-rate*(g+penalty*b) for b, g, penalty in zip(beta, gradient, penalties)]
                        for beta, gradient in zip(coefficients, grad)]
    return {"means": means, "scales": scales, "coefficients": coefficients,
            "interaction": interaction, "training_ids": [r["id"] for r in train],
            "effective_rows": total, "weighted_label_counts": count,
            "maximum_training_date": max(r["date"] for r in train)}


def predict(model, row):
    x = design(row, model["means"], model["scales"], model["interaction"])
    return softmax([sum(b*v for b, v in zip(beta, x)) for beta in model["coefficients"]])


def result(rows, arm):
    out = metrics(rows, arm)
    probabilities = [r["probabilities"][arm] for r in rows]
    predicted = [max(range(3), key=p.__getitem__) for p in probabilities]
    matrix = [[sum(r["label"] == k and t == j for r, t in zip(rows, predicted))
               for j in range(3)] for k in range(3)]
    out.update(n=len(rows), confusion_actual_hda_predicted_hda=matrix,
        predicted_counts=dict(Counter(predicted)),
        away_recall=matrix[2][2]/sum(matrix[2]) if sum(matrix[2]) else None,
        away_precision=matrix[2][2]/sum(m[2] for m in matrix) if sum(m[2] for m in matrix) else None,
        mean_probability=[mean([p[k] for p in probabilities]) for k in range(3)])
    return out


def run(output):
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new_directory")
    output.mkdir()
    dump(output/"policy.json", {**POLICY, "direction_feature_names": NAMES})
    old, current, phases, coverage, hashes = [], [], [], {}, {}
    for code, league in LEAGUES.items():
        rows, fixtures, info = load_old(league)
        old.extend(rows)
        path = ROOT.parent/"admission_source_completion_2026-10-31/native_features"/(code+".raw")
        native, _, _ = queue(json.loads(path.read_text()), league=league, cutoff="2026-10-31")
        current.extend({**r, "season": "2026"} for r in native)
        phases.extend({"id": f"local2025:{league}:{i}", "season": "2025", "league": league,
                       "date": f["date"]} for i, f in enumerate(fixtures)
                      if f["home_goals"] is not None and f["away_goals"] is not None)
        hashes.update(zip(info["source_paths"], info["source_hashes"]))
        hashes[str(path)] = sha(path)
        coverage[league] = {**info, "old_total_results": len(fixtures),
                           "current_finished": len(native)}
    phases.extend(current)
    old_ready = [f for r in old if (f := direction_features(r, old, phases)) is not None]
    ready = [f for r in current if (f := direction_features(r, current, phases)) is not None]
    for league, info in coverage.items():
        info["old_ready"] = sum(r["league"] == league for r in old_ready)
        info["current_ready"] = sum(r["league"] == league for r in ready)
        info["current_cold_start"] = info["current_finished"]-info["current_ready"]
    frozen_path = ROOT.parent/"dynamic_strength_residual_2026-10-31/verified/predictions.json"
    frozen = {(r["league"], r["id"]): r for r in json.loads(frozen_path.read_text())}
    hashes[str(frozen_path)] = sha(frozen_path)
    dump(output/"coverage.json", coverage)
    dump(output/"old_features.json", old_ready)
    dump(output/"current_features.json", ready)
    dump(output/"phase_rows.json", phases)
    predictions, packages = [], []
    for day in sorted({r["date"] for r in ready}):
        for league in LEAGUES.values():
            queries = [r for r in ready if r["date"] == day and r["league"] == league]
            if not queries:
                continue
            prior_current = [r for r in ready if r["league"] == league and r["date"] < day]
            prior_old = [r for r in old_ready if r["league"] == league and r["date"] < day]
            train = prior_old+prior_current
            models = {"warm_direction": fit(train, interaction=False),
                      "warm_phase": fit(train, interaction=True)}
            if len(prior_current) >= POLICY["minimum_current_training_rows"]:
                models["current_direction"] = fit(prior_current, interaction=False)
            packages.append({"league": league, "date": day, "models": models})
            for r in queries:
                ref = frozen.get((league, r["id"]))
                ps = {arm: predict(m, r) for arm, m in models.items()}
                ps["poisson"] = r["offset_probability"]
                if ref:
                    assert r["date"] == ref["date"] and r["goals"] == ref["goals"]
                    ps["reference"] = ref["arms"]["previous_gate"]["prob"]
                    ps["dynamic_attack"] = ref["arms"]["dynamic_attack"]["prob"]
                    if ref["market_binding"]["passed"]:
                        ps["market"] = ref["market_binding"]["market_prob"]
                # 平滑只用于避免概率损失无穷，Top1仍为固定主胜；不当作概率模型。
                ps["always_home_direction_only"] = [1-2e-12, 1e-12, 1e-12]
                predictions.append({**r, "probabilities": ps, "matched_reference": bool(ref),
                                    "market_passed": "market" in ps})
        print(json.dumps({"completed_day": day, "rows": len(predictions)}), flush=True)
    dump(output/"packages.json", packages)
    dump(output/"predictions.json", predictions)
    cohorts = {"same_180_three_markets": [r for r in predictions if r["market_passed"]],
               "all_260_features": predictions,
               "additional_74_features": [r for r in predictions if not r["matched_reference"]]}
    results = {}
    for name, rows in cohorts.items():
        arms = sorted({arm for r in rows for arm in r["probabilities"]})
        results[name] = {arm: result(subset, arm) for arm in arms
            if (subset := [r for r in rows if arm in r["probabilities"]])}
        results[name]["by_league"] = {league: {arm: result(subset, arm) for arm in arms
            if (subset := [r for r in rows if r["league"] == league and arm in r["probabilities"]])}
            for league in LEAGUES.values()}
    dump(output/"metrics.json", results)
    all_rows = old_ready+ready
    index = {(r["league"], r["id"]): r for r in old+current}
    phase_index = {(r["league"], r["id"]): r for r in phases}
    violations = []
    for r in all_rows:
        for identities, source in ((r["denominator_ids"], index),
                                   (r["phase_dependency_ids"], phase_index)):
            for identity in identities:
                dependency = source[(r["league"], identity)]
                if dependency["season"] != r["season"] or (
                    date.fromisoformat(r["date"])-date.fromisoformat(dependency["date"])).days < (
                        2 if r["season"] == "2025" else 1):
                    violations.append([r["id"], identity])
    for pack in packages:
        for model in pack["models"].values():
            if any(index[(pack["league"], i)]["date"] >= pack["date"] for i in model["training_ids"]):
                violations.append([pack["league"], pack["date"]])
    for path in (Path(__file__), ROOT/"scripts/research_draw_season_transfer.py",
                 ROOT/"scripts/research_native_walkforward.py", ROOT/"domain/research_draw_models.py",
                 ROOT/"domain/research_walkforward.py"):
        hashes[str(path)] = sha(path)
    dump(output/"verification.json", {"source_hashes": hashes, "leakage_violations": violations,
         "valid_probabilities": all(min(p) > 0 and abs(sum(p)-1) < 1e-12
                                   for r in predictions for p in r["probabilities"].values()),
         "not_production_qualification": True, "old_identity_isolated_local_name_key": True})
    assert not violations


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output.resolve())
