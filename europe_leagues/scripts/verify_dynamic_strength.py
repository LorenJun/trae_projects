"""从原文独立复算动态状态、比分概率、残差制品推理与逐日配对区间。"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
from zoneinfo import ZoneInfo


def recompute_state(target, history):
    prior = [r for r in history if r["date"] < target["date"]]
    age = lambda r: 2**(-((datetime.fromisoformat(target["date"])-datetime.fromisoformat(r["date"])).days)/30)
    mass = sum(age(r) for r in prior)
    league = [max(.3, sum(age(r)*r["xg"][s] for r in prior)/mass) for s in (0, 1)]
    conv = (sum(age(r)*sum(r["goals"]) for r in prior)+8)/(sum(age(r)*sum(r["xg"]) for r in prior)+8)
    teams = {}
    for r in prior:
        for s in (0, 1):
            teams.setdefault(r["home_id"] if s == 0 else r["away_id"], []).append((r, s))
    raw = {team: [(sum(age(r)*r["xg"][s ^ j]/league[s ^ j] for r, s in entries)+6) /
                  (sum(age(r) for r, _ in entries)+6) for j in (0, 1)]
           for team, entries in teams.items()}
    states = []
    for s, key in enumerate(("home_id", "away_id")):
        entries = teams[target[key]]
        venue = [(r, i) for r, i in entries if i == s]
        n, vn = sum(age(r) for r, _ in entries), sum(age(r) for r, _ in venue)
        rates, shifts = [], []
        for j in (0, 1):
            observations = [(r["xg"][i ^ j]/league[i ^ j]) /
                             raw[r["away_id"] if i == 0 else r["home_id"]][1 ^ j]
                            for r, i in entries]
            mean = (sum(v*age(r) for v, (r, _) in zip(observations, entries))+6)/(n+6)
            long = (sum(observations)+6)/(len(entries)+6)
            v_sum = sum(age(r)*(r["xg"][i ^ j]/league[i ^ j]) /
                        raw[r["away_id"] if i == 0 else r["home_id"]][1 ^ j] for r, i in venue)
            rates.append((v_sum+4*mean)/(vn+4))
            shifts.append(math.log(mean/long))
        conversions = [max(.5*conv, min(2*conv,
            (sum(age(r)*r["goals"][i ^ j] for r, i in entries)+8*conv)/
            (sum(age(r)*r["xg"][i ^ j] for r, i in entries)+8))) for j in (0, 1)]
        low = (sum(age(r)*(sum(r["goals"]) <= 2) for r, _ in entries)+
               4*sum(age(r)*(sum(r["goals"]) <= 2) for r in prior)/mass)/(n+4)
        states.append({"team_id": target[key], "attack": rates[0], "defense": rates[1],
                       "attack_shift": shifts[0], "defense_shift": shifts[1],
                       "finishing": conversions[0], "conceding": conversions[1],
                       "low_score_rate": low, "effective_matches": n,
                       "history_ids": [r["id"] for r, _ in entries],
                       "venue_ids": [r["id"] for r, _ in venue]})
    h, a = states
    xg = [max(.15, min(5., league[0]*h["attack"]*a["defense"])),
          max(.15, min(5., league[1]*a["attack"]*h["defense"]))]
    goals = [max(.15, min(5., xg[0]*math.sqrt(h["finishing"]*a["conceding"]))),
             max(.15, min(5., xg[1]*math.sqrt(a["finishing"]*h["conceding"])))]
    return {"states": states, "league_xg": league, "league_conversion": conv,
            "xg_offsets": xg, "goal_offsets": goals, "denominator_ids": [r["id"] for r in prior],
            "max_day": max(r["date"] for r in prior)}


def differences(a, b):
    if isinstance(a, dict):
        assert set(a) == set(b)
        return max((differences(a[k], b[k]) for k in a), default=0.)
    if isinstance(a, list):
        assert len(a) == len(b)
        return max((differences(x, y) for x, y in zip(a, b)), default=0.)
    if isinstance(a, (int, float)):
        return abs(a-b)
    assert a == b
    return 0.


def score_probability(lambdas, rho):
    h, a = lambdas
    rho = max(-.999/max(h, a), min(.999, .999/(h*a), rho))
    probabilities = [0., 0., 0.]
    low = 0.
    for i in range(60):
        for j in range(60):
            tau = {(0, 0): 1-h*a*rho, (0, 1): 1+h*rho,
                   (1, 0): 1+a*rho, (1, 1): 1-rho}.get((i, j), 1.)
            p = math.exp(-h-a+i*math.log(h)+j*math.log(a)-math.lgamma(i+1)-math.lgamma(j+1))*tau
            probabilities[0 if i > j else 1 if i == j else 2] += p
            if (i, j) in ((0, 0), (1, 1)):
                low += p
    total = sum(probabilities)
    return [v/total for v in probabilities], low/total


def residual_probability(row, state, base, lambdas, heads):
    h, a = state["states"]
    weak = 2 if base[0] > base[2] else 0
    favorite = 2 if weak == 0 else 0
    w, f = (a, h) if weak == 2 else (h, a)
    features = {
        "draw": [sum(lambdas), abs(math.log(lambdas[0]/lambdas[1])),
                 (h["low_score_rate"]+a["low_score_rate"])/2, abs(math.log(h["finishing"]/a["finishing"]))],
        "weak": [w["attack_shift"]-f["attack_shift"], f["defense_shift"]-w["defense_shift"],
                 math.log(w["finishing"]/f["finishing"]), math.log(f["conceding"]/w["conceding"])]}
    offsets = {"draw": math.log(base[1]/(1-base[1])), "weak": math.log(base[weak]/base[favorite])}
    q = {}
    for head, offset in offsets.items():
        model = heads.get(head)
        if model:
            assert model["head"] == head and model["league"] == row["league"]
            assert model["max_day"] < model["cutoff"] == row["date"]
            x = [1.]+[(v-m)/s for v, m, s in zip(features[head], model["means"], model["scales"])]
            offset += model["shrink"]*sum(b*v for b, v in zip(model["beta"], x))
        q[head] = 1/(1+math.exp(-max(-40., min(40., offset))))
    p = [0., q["draw"], 0.]
    p[weak], p[favorite] = (1-q["draw"])*q["weak"], (1-q["draw"])*(1-q["weak"])
    return p


def verify(source_dir, baseline_dir, output):
    source, base, output = map(Path, (source_dir, baseline_dir, output))
    spec = json.loads((output/"spec.json").read_text())
    rows = json.loads((output/"predictions.json").read_text())
    packages = json.loads((output/"packages.json").read_text())
    metrics = json.loads((output/"metrics.json").read_text())
    old = json.loads((base/"predictions.json").read_text())
    old_map = {(r["league"], r["id"]): r for r in old}
    raw_histories = {}
    for code, league in (("EPL", "premier_league"), ("La_liga", "la_liga"),
                        ("Serie_A", "serie_a"), ("Bundesliga", "bundesliga"), ("Ligue_1", "ligue_1")):
        raw = (source/(code+".raw")).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == spec["native_sha256"][league]
        history = []
        for r in json.loads(raw)["dates"]:
            dt = datetime.fromisoformat(r["datetime"]).replace(tzinfo=timezone.utc)
            day = dt.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
            if r.get("isResult") is not True or day >= spec["cutoff"]:
                continue
            history.append({"id": str(r["id"]), "date": day, "kickoff": dt.isoformat(),
                            "home_id": str(r["h"]["id"]), "away_id": str(r["a"]["id"]),
                            "goals": [int(r["goals"]["h"]), int(r["goals"]["a"])],
                            "xg": [float(r["xG"]["h"]), float(r["xG"]["a"])]})
        raw_histories[league] = sorted(history, key=lambda r: (r["date"], r["kickoff"], r["id"]))
    fold = {(p["league"], p["date"]): p for p in packages}
    assert {(r["league"], r["id"]) for r in rows} == set(old_map)
    max_state, max_prob, violations = 0., 0., 0
    for row in rows:
        old_row = old_map[(row["league"], row["id"])]
        for key in ("market_binding", "features", "enriched_features", "goals", "label"):
            assert row[key] == old_row[key]
        state = recompute_state(row, raw_histories[row["league"]])
        max_state = max(max_state, differences(state, row["dynamic_state"]))
        violations += int(state["max_day"] >= row["date"])
        package = fold[(row["league"], row["date"])]
        assert package["training_max_day"] < row["date"]
        assert not package["tuning_max_day"] or package["tuning_max_day"] < row["date"]
        prior = [r for r in rows if r["league"] == row["league"] and r["date"] < row["date"]]
        assert package["tuning_ids"] == [r["id"] for r in prior]
        for head in ("draw", "weak"):
            artifact = package["heads"][head]
            if artifact:
                expected = [r for r in prior if head == "draw" or r["label"] != 1]
                assert artifact["training_ids"] == [r["id"] for r in expected]
        for kind, key in (("attack", "xg_offsets"), ("conversion", "goal_offsets")):
            model = package["models"][kind]
            x = [1.]+[(v-m)/s for v, m, s in zip(row["enriched_features"][6:10], model["means"], model["scales"])]
            lambdas = [math.exp(max(-3, min(2.3, math.log(state[key][s])+
                       sum(b*v for b, v in zip(model["coefficients"][s], x))))) for s in (0, 1)]
            p, low = score_probability(lambdas, 0.)
            saved = row["arms"]["dynamic_"+kind]
            max_prob = max(max_prob, differences(lambdas, saved["lambdas"]), differences(p, saved["prob"]))
            if kind == "conversion":
                p, low = score_probability(lambdas, package["rho"]["rho"])
                max_prob = max(max_prob, differences(p, row["arms"]["dynamic_dc"]["prob"]),
                               abs(low-row["arms"]["dynamic_dc"]["low_draw_prob"]))
                for arm, heads in (("draw_residual", {"draw": package["heads"]["draw"]}),
                                   ("weak_residual", {"weak": package["heads"]["weak"]}),
                                   ("joint_residual", package["heads"])):
                    predicted = residual_probability(row, state, p, lambdas, heads)
                    max_prob = max(max_prob, differences(predicted, row["arms"][arm]["prob"]))
        assert abs(row["arms"]["weak_residual"]["prob"][1]-row["arms"]["dynamic_dc"]["prob"][1]) < 1e-12
    eligible = [r for r in rows if r["market_binding"]["passed"]]
    for arm, measured in metrics["arms"].items():
        hits, tp, fp, nll, brier = 0, 0, 0, 0., 0.
        for row in eligible:
            p, y = row["arms"][arm]["prob"], row["label"]
            assert abs(sum(p)-1) < 1e-12 and min(p) > 0
            pick = max(range(3), key=p.__getitem__)
            hits += pick == y
            tp += pick == y == 1
            fp += pick == 1 and y != 1
            nll -= math.log(p[y])
            brier += sum((v-int(i == y))**2 for i, v in enumerate(p))
        assert (hits, tp, fp) == (measured["top1_hits"], measured["draw_tp"], measured["draw_fp"])
        assert abs(nll/len(eligible)-measured["nll"]) < 5.1e-7
        assert abs(brier/len(eligible)-measured["brier"]) < 5.1e-7
    assert violations == 0 and max_state < 1e-12 and max_prob < 2e-12
    paired = {}
    for arm, reference in (("dynamic_attack", "previous_gate"), ("dynamic_dc", "previous_gate"),
                           ("dynamic_conversion", "dynamic_attack"), ("joint_residual", "dynamic_dc")):
        clusters = {}
        rescued = damaged = 0
        for row in eligible:
            before, after = row["arms"][reference]["prob"], row["arms"][arm]["prob"]
            y = row["label"]
            cb, ca = max(range(3), key=before.__getitem__) == y, max(range(3), key=after.__getitem__) == y
            rescued += ca and not cb
            damaged += cb and not ca
            clusters.setdefault(row["date"], []).append([int(ca)-int(cb), math.log(before[y]/after[y]),
                sum((after[i]-int(i == y))**2-(before[i]-int(i == y))**2 for i in range(3))])
        groups = list(clusters.values())
        rng, samples = random.Random(20261031), [[], [], []]
        for _ in range(5000):
            sampled = [r for _ in groups for r in rng.choice(groups)]
            for i in range(3):
                samples[i].append(sum(r[i] for r in sampled)/len(sampled))
        ci = {k: [sorted(v)[124], sorted(v)[4874]] for k, v in zip(("accuracy", "nll", "brier"), samples)}
        n = rescued+damaged
        pvalue = min(1., 2*sum(math.comb(n, i) for i in range(min(rescued, damaged)+1))/2**n) if n else 1.
        paired[arm+"_vs_"+reference] = {"rescued": rescued, "damaged": damaged,
                                       "mcnemar_p": pvalue, "day_cluster_95_ci": ci}
    report = {"passed": True, "predictions": len(rows), "three_market_count": len(eligible),
              "packages": len(packages), "same_day_violations": violations,
              "max_state_difference": max_state, "max_probability_difference": max_prob,
              "coverage": "raw state formulas, frozen bindings, stored score/head inference, metrics; "
                          "not independent optimizer refit; residual arms have no joint score distribution",
              "paired": paired, "date_clusters": len({r["date"] for r in eligible}),
              "bootstrap_count": 5000, "bootstrap_seed": 20261031}
    (output/"verification.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--baseline-dir", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    verify(args.source_dir, args.baseline_dir, args.output)
