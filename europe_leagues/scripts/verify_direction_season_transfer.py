"""从原始赛程/xG独立复算三分类方向研究、时间隔离与配对区间。"""
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import random


def read(path):
    return json.loads(Path(path).read_text())


def avg(values):
    return sum(values)/len(values)


def interval(values):
    values = sorted(values)
    return [values[int((len(values)-1)*q)] for q in (.025, .975)]


def raw_sources(folder):
    verification, coverage = read(folder/"verification.json"), read(folder/"coverage.json")
    for path, expected in verification["source_hashes"].items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == expected, path
    old, current, phases = [], [], []
    mapping = {"EPL": "premier_league", "La_liga": "la_liga", "Serie_A": "serie_a",
               "Bundesliga": "bundesliga", "Ligue_1": "ligue_1"}
    for league, info in coverage.items():
        xg, schedule = [read(path) for path in info["source_paths"]]
        assert str(schedule["season"]) == "2025"
        teams = xg["historical_seasons"]["2025"]
        aliases = info["local_name_variants"]
        for i, f in enumerate(schedule["fixtures"]):
            if f["home_goals"] is None or f["away_goals"] is None:
                continue
            identity = f"local2025:{league}:{i}"
            phases.append({"id": identity, "league": league, "season": "2025", "date": f["date"]})
            candidates = [[m for m in teams.get(aliases.get(f[key], f[key]), {}).get("matches", [])
                           if m["date"] == f["date"] and m["h_a"] == side]
                          for key, side in (("home", "h"), ("away", "a"))]
            if any(len(matches) != 1 for matches in candidates):
                continue
            h, a = [matches[0] for matches in candidates]
            if ([h["scored"], h["missed"]] != [f["home_goals"], f["away_goals"]] or
                [a["scored"], a["missed"]] != [f["away_goals"], f["home_goals"]] or
                max(abs(h["xg_for"]-a["xga"]), abs(h["xga"]-a["xg_for"])) > 1e-5):
                continue
            old.append({"id": identity, "league": league, "season": "2025", "date": f["date"],
                        "home_id": aliases.get(f["home"], f["home"]),
                        "away_id": aliases.get(f["away"], f["away"]),
                        "goals": [h["scored"], a["scored"]], "xg": [h["xg_for"], a["xg_for"]]})
    for path in verification["source_hashes"]:
        path = Path(path)
        if path.suffix != ".raw":
            continue
        league = mapping[path.stem]
        for r in read(path)["dates"]:
            if r.get("isResult") is not True:
                continue
            kickoff = datetime.fromisoformat(r["datetime"]).replace(tzinfo=timezone.utc)
            day = kickoff.astimezone(timezone(timedelta(hours=8))).date().isoformat()
            if day >= "2026-10-31":
                continue
            current.append({"id": str(r["id"]), "league": league, "season": "2026",
                "date": day, "kickoff": kickoff.isoformat(), "home_id": str(r["h"]["id"]),
                "away_id": str(r["a"]["id"]), "goals": [int(r["goals"][s]) for s in ("h", "a")],
                "xg": [float(r["xG"][s]) for s in ("h", "a")]})
    old.sort(key=lambda r: (r["date"], r["id"]))
    current.sort(key=lambda r: (r["date"], r["kickoff"], r["id"]))
    phases.extend(current)
    return old+current, phases


def independent_features(row, source, phase_rows, policy):
    minimum = 2 if row["season"] == "2025" else 1
    past = [r for r in source if r["league"] == row["league"] and r["season"] == row["season"]
            and (date.fromisoformat(row["date"])-date.fromisoformat(r["date"])).days >= minimum]
    denominator = [max(.3, avg([r["xg"][s] for r in past])) for s in (0, 1)]
    league_low = avg([float(sum(r["goals"]) <= 2) for r in past])
    states, histories = [], []
    for side, team in enumerate((row["home_id"], row["away_id"])):
        history = [(r, int(r["away_id"] == team)) for r in past
                   if team == r["home_id"] or team == r["away_id"]]
        assert len(history) >= 3
        recent = history[-5:]
        venue = [(r, s) for r, s in history if s == side]
        base = [avg([r["xg"][s ^ against] for r, s in history]) for against in (0, 1)]
        venue_rates = [(sum(r["xg"][s ^ against] for r, s in venue)+4*base[against])/(len(venue)+4)
                       for against in (0, 1)]
        recent_rates = [(sum(r["xg"][s ^ against] for r, s in recent)+4*base[against])/(len(recent)+4)
                        for against in (0, 1)]
        conversions = [(sum(r["goals"][s ^ against] for r, s in recent)+8)/
                       (sum(r["xg"][s ^ against] for r, s in recent)+8) for against in (0, 1)]
        low = (sum(sum(r["goals"]) <= 2 for r, _ in recent)+4*league_low)/(len(recent)+4)
        pace = (avg([sum(r["xg"]) for r, _ in recent])-
                avg([sum(r["xg"]) for r, _ in history]))/sum(denominator)
        states.append(base+venue_rates+recent_rates+conversions+[low, pace])
        histories.append([r["id"] for r, _ in history])
    h, a = states
    lam = [max(.15, min(5., h[2]*a[3]/denominator[0])),
           max(.15, min(5., a[2]*h[3]/denominator[1]))]
    recent_lam = [max(.15, h[4]*a[5]/denominator[0]), max(.15, a[4]*h[5]/denominator[1])]
    signed = math.log(lam[0]/lam[1])
    general = math.log(max(.15, h[0]*a[1]/denominator[0])/
                       max(.15, a[0]*h[1]/denominator[1]))
    values = [signed, sum(lam), abs(signed), math.log(recent_lam[0]/recent_lam[1])-signed,
              math.log(h[6]/a[6]), math.log(h[6]*a[6])/2, (h[8]+a[8])/2, (h[9]+a[9])/2,
              signed-general, math.log(max(.15, h[0])/max(.15, a[0])),
              math.log(max(.15, a[1])/max(.15, h[1])), math.log(a[7]/h[7])]
    ids = [r["id"] for r in phase_rows if r["league"] == row["league"]
           and r["season"] == row["season"]
           and (date.fromisoformat(row["date"])-date.fromisoformat(r["date"])).days >= minimum]
    phase = len(ids)/policy["season_match_counts"][row["league"]]
    return values, phase, histories, {r["id"] for r in past}, set(ids)


def vector(row, model, policy):
    base = [(v-m)/s for v, m, s in zip(row["direction_features"], model["means"], model["scales"])]
    if not model["interaction"]:
        return [1.]+base
    stage, season = row["phase"]-policy["phase_center"], float(row["season"] == "2026")
    return [1.]+base+[stage]+[stage*base[i] for i in policy["phase_interaction_indices"]]+[
        season]+[season*base[i] for i in policy["current_season_interaction_indices"]]


def prob(beta, values):
    logits = [sum(w*x for w, x in zip(b, values)) for b in beta]
    exp = [math.exp(v-max(logits)) for v in logits]
    return [p/sum(exp) for p in exp]


def independent_fit(train, model, policy):
    weights = [policy["old_weight"] if r["season"] == "2025" else 1. for r in train]
    total = sum(weights)
    dimensions = len(train[0]["direction_features"])
    means = [sum(w*r["direction_features"][i] for w, r in zip(weights, train))/total
             for i in range(dimensions)]
    scales = [max(.1, (sum(w*(r["direction_features"][i]-means[i])**2
                           for w, r in zip(weights, train))/total)**.5) for i in range(dimensions)]
    assert max(abs(a-b) for a, b in zip(means, model["means"])) < 1e-10
    assert max(abs(a-b) for a, b in zip(scales, model["scales"])) < 1e-10
    xs = [vector(r, {**model, "means": means, "scales": scales}, policy) for r in train]
    count = [sum(w*(r["label"] == k) for w, r in zip(weights, train)) for k in range(3)]
    assert count == model["weighted_label_counts"] and min(count) > 0
    beta = [[math.log((n+1)/(total+3))]+[0.]*(len(xs[0])-1) for n in count]
    penalty = [0.]+[policy["ridge"]]*dimensions+[
        policy["interaction_ridge"]]*(len(xs[0])-dimensions-1)
    for step in range(policy["steps"]):
        gradient = [[0.]*len(xs[0]) for _ in range(3)]
        for r, x, w in zip(train, xs, weights):
            p = prob(beta, x)
            for k in range(3):
                error = (w/total)*(p[k]-int(r["label"] == k))
                for j in range(len(x)):
                    gradient[k][j] += error*x[j]
        rate = policy["learning_rate"]/math.sqrt(1+step/60)
        for k in range(3):
            beta[k] = [b-rate*(g+penalty[j]*b) for j, (b, g) in enumerate(zip(beta[k], gradient[k]))]
    return max(abs(a-b) for ba, bb in zip(beta, model["coefficients"]) for a, b in zip(ba, bb))


def run(folder):
    policy = read(folder/"policy.json")
    raw, phases = raw_sources(folder)
    rows = read(folder/"old_features.json")+read(folder/"current_features.json")
    predictions, packages = read(folder/"predictions.json"), read(folder/"packages.json")
    feature_diff, probability_diff, coefficient_diff = 0., 0., 0.
    for row in rows:
        values, phase, histories, denominator, phase_ids = independent_features(row, raw, phases, policy)
        assert histories == row["history_dependencies"]
        assert denominator == set(row["denominator_ids"]) and phase_ids == set(row["phase_dependency_ids"])
        assert phase == row["phase"]
        feature_diff = max(feature_diff, max(abs(a-b) for a, b in zip(values, row["direction_features"])))
        original = next(r for r in raw if r["league"] == row["league"] and r["id"] == row["id"])
        assert original["goals"] == row["goals"] and original["xg"] == row["xg"]
        assert row["label"] == (0 if original["goals"][0] > original["goals"][1] else
                                1 if original["goals"][0] == original["goals"][1] else 2)
    model_index = {(p["league"], p["date"]): p["models"] for p in packages}
    row_index = {(r["league"], r["id"]): r for r in rows}
    refits = []
    # 五联赛首日基础头及末日交互头，从标签重新训练，不只复算推理公式。
    selected = {(league, edge, arm) for league in {p["league"] for p in packages}
                for edge, arm in ((min(p["date"] for p in packages if p["league"] == league), "warm_direction"),
                                  (max(p["date"] for p in packages if p["league"] == league), "warm_phase"))}
    for pack in packages:
        for arm, model in pack["models"].items():
            train = [row_index[(pack["league"], identity)] for identity in model["training_ids"]]
            expected = [r["id"] for r in rows if r["league"] == pack["league"] and r["date"] < pack["date"]
                        and (arm != "current_direction" or r["season"] == "2026")]
            assert model["training_ids"] == expected
            assert max(r["date"] for r in train) == model["maximum_training_date"] < pack["date"]
            if (pack["league"], pack["date"], arm) in selected:
                delta = independent_fit(train, model, policy)
                coefficient_diff = max(coefficient_diff, delta)
                refits.append({"league": pack["league"], "date": pack["date"], "arm": arm, "difference": delta})
    for row in predictions:
        for arm, model in model_index[(row["league"], row["date"])].items():
            p = prob(model["coefficients"], vector(row, model, policy))
            probability_diff = max(probability_diff, max(abs(a-b) for a, b in zip(p, row["probabilities"][arm])))
    assert feature_diff < 1e-10 and probability_diff < 1e-10 and coefficient_diff < 1e-10
    scores = read(folder/"metrics.json")
    for cohort, selection in (
        ("same_180_three_markets", [r for r in predictions if r["market_passed"]]),
        ("all_260_features", predictions),
        ("additional_74_features", [r for r in predictions if not r["matched_reference"]])):
        for arm, metric in scores[cohort].items():
            if arm == "by_league":
                continue
            group = [r for r in selection if arm in r["probabilities"]]
            nll = avg([-math.log(r["probabilities"][arm][r["label"]]) for r in group])
            brier = avg([sum((p-int(i == r["label"]))**2
                        for i, p in enumerate(r["probabilities"][arm])) for r in group])
            # 既有统一指标输出按六位小数保存；逐场概率仍按1e-10复算。
            assert abs(nll-metric["nll"]) <= 5.01e-7 and abs(brier-metric["brier"]) <= 5.01e-7
            matrix = [[sum(r["label"] == k and max(range(3),
                key=r["probabilities"][arm].__getitem__) == j for r in group)
                for j in range(3)] for k in range(3)]
            assert matrix == metric["confusion_actual_hda_predicted_hda"]
            assert sum(matrix[k][k] for k in range(3)) == metric["top1_hits"]
    cohort = [r for r in predictions if r["market_passed"]]
    assert len(cohort) == 180 and len(predictions) == 260
    groups = defaultdict(list)
    for r in cohort:
        groups[r["date"]].append(r)
    days, rng, comparisons = list(groups), random.Random(20261031), {}
    def differences(r, a, b):
        p, q, y = r["probabilities"][a], r["probabilities"][b], r["label"]
        tp, tq = max(range(3), key=p.__getitem__), max(range(3), key=q.__getitem__)
        return [int(tp == y)-int(tq == y), -math.log(p[y])+math.log(q[y]),
                sum((p[k]-int(k == y))**2-(q[k]-int(k == y))**2 for k in range(3)),
                int(y == 2 and tp == 2)-int(y == 2 and tq == 2)]
    for a, b in (("warm_direction", "reference"), ("warm_phase", "reference"),
                 ("warm_phase", "warm_direction"), ("warm_phase", "market")):
        daily = {d: [sum(differences(r, a, b)[i] for r in groups[d]) for i in range(4)] for d in days}
        samples = []
        for _ in range(5000):
            selected_days = rng.choices(days, k=len(days))
            n = sum(len(groups[d]) for d in selected_days)
            away = sum(sum(r["label"] == 2 for r in groups[d]) for d in selected_days)
            samples.append([sum(daily[d][i] for d in selected_days)/(away if i == 3 else n)
                            for i in range(4)])
        comparisons[a+"_minus_"+b] = {
            "accuracy_delta_ci95": interval([s[0] for s in samples]),
            "nll_delta_ci95": interval([s[1] for s in samples]),
            "brier_delta_ci95": interval([s[2] for s in samples]),
            "away_recall_delta_ci95": interval([s[3] for s in samples]),
            "rescued": sum(differences(r, a, b)[0] == 1 for r in cohort),
            "damaged": sum(differences(r, a, b)[0] == -1 for r in cohort)}
    ratio_changed = {arm: sum(abs(r["probabilities"][arm][0]/r["probabilities"][arm][2]-
                        r["probabilities"]["reference"][0]/r["probabilities"]["reference"][2]) > 1e-10
                       for r in cohort) for arm in ("warm_direction", "warm_phase")}
    output = {"passed": True, "raw_feature_difference": feature_diff,
              "probability_difference": probability_diff, "refit_coefficient_difference": coefficient_diff,
              "refits": refits, "leakage_violations": 0, "day_cluster_count": len(days),
              "paired_day_cluster_intervals": comparisons, "home_away_ratio_changed": ratio_changed,
              "verifier_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "no_online_acceptance": True}
    (folder/"independent_verification.json").write_text(json.dumps(output, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(output, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    run(parser.parse_args().source.resolve())
