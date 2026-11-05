"""本地25–26平局特征研究及26–27逐日迁移检验；不写生产账本。

运行：../.venv/bin/python3 -B scripts/research_draw_season_transfer.py --output <新目录>
旧赛季仅用本地赛程名字定位同赛季记录，不生成或猜测Understat球队ID。
"""
import argparse
from collections import Counter
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.research_draw_models import auc, distribution
from domain.research_walkforward import describe
from scripts.research_native_walkforward import LEAGUES, queue

NAMES = ["expected_total_xg", "expected_strength_gap", "recent_pace_delta",
         "finishing_compression", "finishing_asymmetry", "recent_low_score_rate",
         "strength_gap_change"]
GROUPS = {"structure": [0, 1], "tempo": [0, 1, 2, 5], "all": list(range(7))}
LOCAL_OLD_NAMES = {"la_liga": {"巴伦西亚": "瓦伦西亚", "赫塔菲": "赫塔费"}}
POLICY = {"old_season_weight": .25, "ridge": .1, "steps": 240,
          "old_history_minimum_day_gap": 2, "minimum_team_matches": 3,
          "old_identity": "isolated_local_season_name_key_not_native_id",
          "market_features": False, "production_activation": False,
          "untouched_holdout": False, "early_phase_arm_added_after_signal_inspection": True}


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                     allow_nan=False) + "\n")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def avg(values):
    return math.fsum(values)/len(values)


def load_old(league):
    path = ROOT/league/"team_xg_understat.json"
    fixture_path = ROOT/league/"season_fixtures_understat.json"
    doc, schedule = json.loads(path.read_text()), json.loads(fixture_path.read_text())
    if str(schedule["season"]) != "2025":
        raise ValueError("old_fixture_season_conflict")
    teams = doc.get("historical_seasons", {}).get("2025", {})
    aliases = LOCAL_OLD_NAMES.get(league, {})
    rows, issues = [], []
    seen = set()
    for i, fixture in enumerate(schedule["fixtures"]):
        key = (fixture["date"], fixture["home"], fixture["away"])
        if key in seen:
            raise ValueError("duplicate_old_fixture")
        seen.add(key)
        goals = [fixture["home_goals"], fixture["away_goals"]]
        if any(v is None for v in goals):
            issues.append({"pointer": i, "reason": "missing_finished_score"})
            continue
        matches = []
        for side, field in enumerate(("home", "away")):
            candidates = [(j, m) for j, m in enumerate(
                teams.get(aliases.get(fixture[field], fixture[field]), {}).get("matches", []))
                if m["date"] == fixture["date"] and m["h_a"] == ("h" if side == 0 else "a")]
            if len(candidates) != 1:
                break
            j, m = candidates[0]
            if [m["scored"], m["missed"]] != [goals[side], goals[1-side]]:
                break
            matches.append((j, m))
        if len(matches) != 2:
            issues.append({"pointer": i, "fixture": fixture,
                           "reason": "missing_or_conflicting_local_xg_pair"})
            continue
        h, a = [m for _, m in matches]
        if max(abs(h["xg_for"]-a["xga"]), abs(h["xga"]-a["xg_for"])) > 1e-5:
            issues.append({"pointer": i, "reason": "nonreciprocal_xg"})
            continue
        xg = [float(h["xg_for"]), float(a["xg_for"])]
        if any(not math.isfinite(v) or v < 0 for v in xg+goals):
            raise ValueError("invalid_old_value")
        rows.append({"id": f"local2025:{league}:{i}", "league": league, "season": "2025",
                     "date": fixture["date"], "home_id": aliases.get(fixture["home"], fixture["home"]),
                     "away_id": aliases.get(fixture["away"], fixture["away"]), "home": fixture["home"],
                     "away": fixture["away"], "goals": goals, "xg": xg,
                     "label": 0 if goals[0] > goals[1] else 1 if goals[0] == goals[1] else 2,
                     "fixture_pointer": i, "xg_pointers": [j for j, _ in matches]})
    rows.sort(key=lambda r: (r["date"], r["id"]))
    return rows, schedule["fixtures"], {
        "team_count": len(teams), "paired_matches": len(rows), "issues": issues,
        "local_name_variants": aliases,
        "source_paths": [str(path), str(fixture_path)],
        "source_hashes": [sha(path), sha(fixture_path)]}


def features(row, rows):
    """同赛季窗口；旧日期无时区证明，保守多排除前一日。"""
    gap = 2 if row["season"] == "2025" else 1
    past = [r for r in rows if r["league"] == row["league"]
            and r["season"] == row["season"]
            and (date.fromisoformat(row["date"])-date.fromisoformat(r["date"])).days >= gap]
    if not past:
        return None
    league = [max(.3, avg([r["xg"][s] for r in past])) for s in (0, 1)]
    league_total = sum(league)
    states, dependencies = [], []
    for s, team in enumerate((row["home_id"], row["away_id"])):
        history = [(r, 0 if r["home_id"] == team else 1) for r in past
                   if team in (r["home_id"], r["away_id"])]
        if len(history) < 3:
            return None
        recent, venue = history[-5:], [(r, side) for r, side in history if side == s]
        attack = avg([r["xg"][side] for r, side in history])
        defense = avg([r["xg"][1-side] for r, side in history])
        va = (sum(r["xg"][side] for r, side in venue)+4*attack)/(len(venue)+4)
        vd = (sum(r["xg"][1-side] for r, side in venue)+4*defense)/(len(venue)+4)
        recent_attack = (sum(r["xg"][side] for r, side in recent)+4*attack)/(len(recent)+4)
        recent_defense = (sum(r["xg"][1-side] for r, side in recent)+4*defense)/(len(recent)+4)
        conversion = (sum(r["goals"][side] for r, side in recent)+8)/(
                      sum(r["xg"][side] for r, side in recent)+8)
        low = (sum(sum(r["goals"]) <= 2 for r, _ in recent)+
               4*avg([int(sum(r["goals"]) <= 2) for r in past]))/(len(recent)+4)
        pace = (avg([sum(r["xg"]) for r, _ in recent])-
                avg([sum(r["xg"]) for r, _ in history]))/league_total
        states.append([va, vd, recent_attack, recent_defense, conversion, low, pace])
        dependencies.append([r["id"] for r, _ in history])
    h, a = states
    lambdas = [max(.15, min(5., h[0]*a[1]/league[0])),
               max(.15, min(5., a[0]*h[1]/league[1]))]
    recent_lambdas = [max(.15, h[2]*a[3]/league[0]), max(.15, a[2]*h[3]/league[1])]
    gap_long = abs(math.log(lambdas[0]/lambdas[1]))
    vector = [sum(lambdas), gap_long, (h[6]+a[6])/2,
              (math.log(h[4])+math.log(a[4]))/2, abs(math.log(h[4]/a[4])),
              (h[5]+a[5])/2, abs(math.log(recent_lambdas[0]/recent_lambdas[1]))-gap_long]
    return {**row, "signal_features": vector, "offset_probability": distribution(lambdas)["prob"],
            "history_dependencies": dependencies, "denominator_ids": [r["id"] for r in past],
            "maximum_dependency_date": max(r["date"] for r in past)}


def sigmoid(x):
    return 1/(1+math.exp(-max(-40., min(40., x))))


def fit(train, indices, old_weight):
    weights = [old_weight if r["season"] == "2025" else 1. for r in train]
    total = sum(weights)
    values = [[r["signal_features"][i] for i in indices] for r in train]
    means = [sum(w*x[i] for w, x in zip(weights, values))/total for i in range(len(indices))]
    scales = [max(.1, math.sqrt(sum(w*(x[i]-means[i])**2
               for w, x in zip(weights, values))/total)) for i in range(len(indices))]
    xs = [[1.]+[(v-m)/s for v, m, s in zip(x, means, scales)] for x in values]
    positive = sum(w*(r["label"] == 1) for w, r in zip(weights, train))
    q = (positive+1)/(total+2)
    beta = [math.log(q/(1-q))]+[0.]*len(indices)
    for step in range(240):
        grad = [0.]*len(beta)
        for w, r, x in zip(weights, train, xs):
            error = w*(sigmoid(sum(b*v for b, v in zip(beta, x)))-int(r["label"] == 1))/total
            for i, v in enumerate(x):
                grad[i] += error*v
        rate = .15/math.sqrt(1+step/60)
        beta = [b-rate*(g+(.1*b if i else 0)) for i, (b, g) in enumerate(zip(beta, grad))]
    return {"indices": indices, "means": means, "scales": scales, "beta": beta,
            "effective_rows": total, "training_ids": [r["id"] for r in train]}


def predict(model, row, base):
    x = [1.]+[(row["signal_features"][i]-m)/s for i, m, s in
              zip(model["indices"], model["means"], model["scales"])]
    q = sigmoid(sum(b*v for b, v in zip(model["beta"], x)))
    return [(1-q)*base[0]/(base[0]+base[2]), q, (1-q)*base[2]/(base[0]+base[2])]


def metrics(rows, arm):
    subset = [{**r, "prob": r["probabilities"][arm]} for r in rows]
    out = describe(subset)
    out["draw_auc"] = auc([{"q": r["prob"][1], "y": r["label"] == 1} for r in subset],
                          "q", lambda r: r["y"])
    out["draw_binary_brier"] = avg([(r["prob"][1]-int(r["label"] == 1))**2 for r in subset])
    tp = sum(r["label"] == 1 and max(range(3), key=r["prob"].__getitem__) == 1 for r in subset)
    fp = sum(r["label"] != 1 and max(range(3), key=r["prob"].__getitem__) == 1 for r in subset)
    out.update(draw_tp=tp, draw_fp=fp, draw_precision=tp/(tp+fp) if tp+fp else None)
    return out


def season_stats(rows):
    draws = [r for r in rows if r["goals"][0] == r["goals"][1]]
    return {"n": len(rows), "draws": len(draws), "draw_rate": len(draws)/len(rows),
            "low_draws": sum(r["goals"][0] <= 1 for r in draws),
            "low_draw_share": sum(r["goals"][0] <= 1 for r in draws)/len(draws),
            "total_goals": avg([sum(r["goals"]) for r in rows]),
            "draw_scores": dict(Counter(str(r["goals"][0])+"-"+str(r["goals"][1]) for r in draws))}


def signal_stats(rows):
    output = []
    for i, name in enumerate(NAMES):
        draws, others = [[r["signal_features"][i] for r in rows if (r["label"] == 1) == y]
                         for y in (True, False)]
        output.append({"name": name, "draw_mean": avg(draws), "other_mean": avg(others),
                       "auc_increasing": auc([{"q": r["signal_features"][i], "y": r["label"] == 1}
                                            for r in rows], "q", lambda r: r["y"])})
    return output


def run(output):
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new_directory")
    output.mkdir()
    dump(output/"policy.json", {**POLICY, "feature_names": NAMES, "feature_groups": GROUPS,
                               "local_old_name_variants": LOCAL_OLD_NAMES})
    old_all, current_all, audit, sources = [], [], {}, {}
    for code, league in LEAGUES.items():
        old, fixtures, info = load_old(league)
        old_all.extend(old)
        path = ROOT.parent/"admission_source_completion_2026-10-31/native_features"/(code+".raw")
        current, _, _ = queue(json.loads(path.read_text()), league=league, cutoff="2026-10-31")
        current = [{**r, "season": "2026"} for r in current]
        current_all.extend(current)
        fixture_rows = [{"goals": [r["home_goals"], r["away_goals"]], "date": r["date"]}
                        for r in fixtures if r["home_goals"] is not None and r["away_goals"] is not None]
        audit[league] = {**info, "old_full_results": season_stats(fixture_rows),
                        "old_same_calendar_phase": season_stats(
                            [r for r in fixture_rows if r["date"] < "2025-10-31"]),
                        "old_paired_stats": season_stats(old), "current_stats": season_stats(current)}
        sources[str(path)] = sha(path)
        sources.update(zip(info["source_paths"], info["source_hashes"]))
    old_ready = [f for r in old_all if (f := features(r, old_all)) is not None]
    current_ready = [f for r in current_all if (f := features(r, current_all)) is not None]
    dump(output/"coverage.json", audit)
    dump(output/"old_features.json", old_ready)
    dump(output/"current_features.json", current_ready)
    dump(output/"signals.json", {league: {
        season: signal_stats([r for r in rows if r["league"] == league])
        for season, rows in (("2025", old_ready),
                            ("2025_early", [r for r in old_ready if r["date"] < "2025-10-31"]),
                            ("2026", current_ready))}
        for league in LEAGUES.values()})
    frozen_path = ROOT.parent/"dynamic_strength_residual_2026-10-31/verified/predictions.json"
    frozen = {(r["league"], r["id"]): r for r in json.loads(frozen_path.read_text())}
    sources[str(frozen_path)] = sha(frozen_path)
    predictions, packages = [], []
    for day in sorted({r["date"] for r in current_ready}):
        for league in LEAGUES.values():
            queries = [r for r in current_ready if r["date"] == day and r["league"] == league]
            if not queries:
                continue
            train_current = [r for r in current_ready if r["date"] < day and r["league"] == league]
            train_old = [r for r in old_ready if r["date"] < day and r["league"] == league]
            models = {f"warm_{key}": fit(train_old+train_current, indices, .25)
                      for key, indices in GROUPS.items()}
            models["blind_pool"] = fit(train_old+train_current, GROUPS["all"], 1.)
            models["early_phase_warm"] = fit(
                [r for r in train_old if r["date"] < "2025-10-31"]+train_current,
                GROUPS["all"], .25)
            if len(train_current) >= 12:
                models["current_only"] = fit(train_current, GROUPS["all"], .25)
            packages.append({"date": day, "league": league, "models": models,
                             "maximum_training_date": max(r["date"] for r in train_old+train_current)})
            for r in queries:
                reference = frozen.get((league, r["id"]))
                base = reference["arms"]["previous_gate"]["prob"] if reference else r["offset_probability"]
                probabilities = {arm: predict(model, r, base) for arm, model in models.items()}
                probabilities["reference"] = base
                predictions.append({**r, "probabilities": probabilities,
                                    "matched_reference": reference is not None,
                                    "market_passed": bool(reference and reference["market_binding"]["passed"])})
        print(json.dumps({"day_completed": day, "predictions": len(predictions)}), flush=True)
    dump(output/"predictions.json", predictions)
    dump(output/"packages.json", packages)
    cohorts = {
        "same_180_three_markets": [r for r in predictions if r["market_passed"]],
        "broader_feature_only": predictions,
        "additional_feature_only": [r for r in predictions if not r["matched_reference"]]}
    results = {}
    for name, rows in cohorts.items():
        arms = ["reference", "current_only", "warm_structure", "warm_tempo", "warm_all",
                "blind_pool", "early_phase_warm"]
        results[name] = {}
        for arm in arms:
            subset = [r for r in rows if arm in r["probabilities"]]
            if subset:
                results[name][arm] = {"n": len(subset), **metrics(subset, arm)}
        results[name]["by_league"] = {league: {
            arm: metrics(subset, arm) for arm in arms if
            (subset := [r for r in rows if r["league"] == league and arm in r["probabilities"]])}
            for league in LEAGUES.values()}
    dump(output/"metrics.json", results)
    index = {(r["league"], r["id"]): r for r in old_all+current_all}
    violations = []
    for r in old_ready+current_ready:
        for identity in r["denominator_ids"]:
            old = index[(r["league"], identity)]
            gap = (date.fromisoformat(r["date"])-date.fromisoformat(old["date"])).days
            if gap < (2 if r["season"] == "2025" else 1) or old["season"] != r["season"]:
                violations.append([r["id"], identity])
    for p in packages:
        for model in p["models"].values():
            if any(index[(p["league"], identity)]["date"] >= p["date"]
                   for identity in model["training_ids"]):
                violations.append(p["date"])
    sources[str(Path(__file__))] = sha(__file__)
    for path in [ROOT/"domain/research_draw_models.py", ROOT/"domain/research_walkforward.py",
                 ROOT/"scripts/research_native_walkforward.py"]:
        sources[str(path)] = sha(path)
    dump(output/"verification.json", {"leakage_violations": violations,
        "old_feature_rows": len(old_ready), "current_feature_rows": len(current_ready),
        "frozen_reference_rows": len(frozen), "matched_reference_rows": sum(r["matched_reference"] for r in predictions),
        "three_market_rows": sum(r["market_passed"] for r in predictions),
        "source_hashes": sources, "all_probabilities_valid": all(
            abs(sum(p)-1) < 1e-12 and min(p) > 0 for r in predictions for p in r["probabilities"].values()),
        "old_xg_missing_native_ids": True, "old_precise_kickoffs_missing": True,
        "historical_sources_retrospective": True, "not_production_qualification": True})
    if violations:
        raise ValueError("temporal_isolation_failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output.resolve())
