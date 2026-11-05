#!/usr/bin/env python3
"""从原生原文字段独立复算特征、制品推理、比分概率及时间依赖；不导入研究模型。"""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path

BEIJING = timezone(timedelta(hours=8))
CODES = {"EPL": "premier_league", "La_liga": "la_liga", "Serie_A": "serie_a",
         "Bundesliga": "bundesliga", "Ligue_1": "ligue_1"}


def mean(values):
    return sum(values) / len(values)


def vector(target, all_rows):
    past = [r for r in all_rows if r["date"] < target["date"]]
    histories, base, attack, defense, deltas, totals, lows, strengths = [], [], [], [], [], [], [], []
    league_xg = [mean([r["xg"][i] for r in past]) for i in range(2)]
    for venue, team in enumerate((target["home_id"], target["away_id"])):
        history = [r for r in past if team in (r["home_id"], r["away_id"])]
        histories.append(history)
        pairs = [(r, 0 if r["home_id"] == team else 1) for r in history]
        for_xg, against_xg = mean([r["xg"][i] for r, i in pairs]), mean([r["xg"][1-i] for r, i in pairs])
        base += [for_xg, against_xg]
        venues = [(r, i) for r, i in pairs if i == venue]
        attack.append((sum(r["xg"][i] for r, i in venues) + 4 * for_xg) / (len(venues) + 4))
        defense.append((sum(r["xg"][1-i] for r, i in venues) + 4 * against_xg) / (len(venues) + 4))
        recent = history[-5:]
        deltas.append(mean([sum(r["xg"]) for r in recent]) - mean([sum(r["xg"]) for r in history]))
        totals.append((sum(sum(r["goals"]) for r in recent) +
                       4 * mean([sum(r["goals"]) for r in history])) / (len(recent) + 4))
        lows.append((sum(sum(r["goals"]) <= 2 for r in recent) +
                     4 * mean([int(sum(r["goals"]) <= 2) for r in past])) / (len(recent) + 4))
        adjusted = []
        for match, side in pairs:
            opponent = match["away_id"] if side == 0 else match["home_id"]
            allowed = [r["xg"][1 if r["home_id"] == opponent else 0] for r in past
                       if opponent in (r["home_id"], r["away_id"])]
            adjusted.append(match["xg"][side] / max(.3, mean(allowed)))
        strengths.append(mean(adjusted))
    lam = [max(.15, min(5, attack[0] * defense[1] / max(.3, league_xg[0]))),
           max(.15, min(5, attack[1] * defense[0] / max(.3, league_xg[1])))]
    return (base + lam + [mean(deltas), mean(totals), mean(lows), abs(lam[0]-lam[1]),
                         strengths[0]-strengths[1]], histories, past)


def softmax(logits):
    values = [math.exp(v - max(logits)) for v in logits]
    return [v / sum(values) for v in values]


def infer(model, values):
    x = [1] + [(v-m)/s for v, m, s in zip(values, model["means"], model["scales"])]
    return softmax([sum(w*v for w, v in zip(line, x)) for line in model["coefficients"]])


def transform(p, prior, tuning):
    w, t = tuning["weight"], tuning["temperature"]
    return softmax([math.log(max(1e-12, w*x+(1-w)*y))/t for x, y in zip(p, prior)])


def score(lambdas, rho, goals):
    h, a = lambdas
    r = max(-.999/max(h, a), min(.999, .999/(h*a), rho))
    def cell(i, j):
        correction = {(0, 0): 1-h*a*r, (0, 1): 1+h*r,
                      (1, 0): 1+a*r, (1, 1): 1-r}.get((i, j), 1)
        return math.exp(-h-a+i*math.log(h)+j*math.log(a)-math.lgamma(i+1)-math.lgamma(j+1)) * correction
    # Independent fixed grid: lambdas capped exp(2.3), 100 goals has negligible tail.
    p = [0., 0., 0.]
    for i in range(100):
        for j in range(100):
            p[0 if i > j else 1 if i == j else 2] += cell(i, j)
    return p, cell(0, 0)+cell(1, 1), cell(*goals), r


def verify(source, baseline, output):
    source, baseline, output = map(Path, (source, baseline, output))
    spec = json.loads((output / "spec.json").read_text())
    predictions = json.loads((output / "predictions.json").read_text())
    packages = json.loads((output / "packages.json").read_text())
    summary = json.loads((output / "metrics.json").read_text())
    for name, sha in spec["baseline_sha256"].items():
        assert hashlib.sha256((baseline / name).read_bytes()).hexdigest() == sha
    raw_rows, by_id = {}, {}
    for code, league in CODES.items():
        raw = (source / (code + ".raw")).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == spec["native_sha256"][league]
        rows = []
        for item in json.loads(raw)["dates"]:
            if item.get("isResult") is not True:
                continue
            time = datetime.fromisoformat(item["datetime"]).replace(tzinfo=timezone.utc)
            day = time.astimezone(BEIJING).date().isoformat()
            if day >= spec["cutoff_exclusive_beijing"]:
                continue
            goals = [int(item["goals"][side]) for side in ("h", "a")]
            rows.append({"id": str(item["id"]), "league": league, "date": day,
                         "kickoff": time.isoformat(), "home_id": str(item["h"]["id"]),
                         "away_id": str(item["a"]["id"]),
                         "xg": [float(item["xG"][side]) for side in ("h", "a")], "goals": goals,
                         "label": 0 if goals[0] > goals[1] else 1 if goals[0] == goals[1] else 2})
        rows.sort(key=lambda r: (r["date"], r["kickoff"], r["id"]))
        raw_rows[league] = rows
        by_id.update({(league, r["id"]): r for r in rows})
    original = {(r["league"], r["id"]): r for r in json.loads((baseline / "predictions.json").read_text())}
    assert set(original) == {(r["league"], r["id"]) for r in predictions}
    package_map = {(p["league"], p["date"]): p for p in packages}
    max_feature, max_probability, max_score = 0., 0., 0.
    eligible_score_probs = {}
    for p in packages:
        rows = raw_rows[p["league"]]
        allowed = [r for r in rows if r["date"] < p["date"] and all(
            sum(old["date"] < r["date"] and team in (old["home_id"], old["away_id"]) for old in rows) >= 3
            for team in (r["home_id"], r["away_id"]))]
        assert [r["id"] for r in allowed] == p["training_ids"]
        assert p["training_max_day"] < p["date"]
        tuning = [r for r in predictions if r["league"] == p["league"] and r["date"] < p["date"]]
        assert [r["id"] for r in tuning] == p["tuning_ids"]
        assert all(p["training_ids"] == p[model]["training_ids"] for model in ("enhanced_model", "score_model"))
        assert p["tuning_max_day"] is None or p["tuning_max_day"] < p["date"]
        body = {k: v for k, v in p.items() if k != "sha256"}
        assert hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() == p["sha256"]
    for row in predictions:
        target = by_id[(row["league"], row["id"])]
        assert all(target[key] == row[key] for key in
                   ("date", "kickoff", "home_id", "away_id", "goals", "label", "xg"))
        values, histories, past = vector(target, raw_rows[row["league"]])
        max_feature = max(max_feature, max(abs(x-y) for x, y in zip(values, row["enriched_features"])))
        assert [r["id"] for r in past] == row["denominator_ids"]
        assert all(row["enriched_history_ids"][side] == [r["id"] for r in hist]
                   for side, hist in zip(("home", "away"), histories))
        assert row["feature_max_day"] < row["date"]
        p = package_map[(row["league"], row["date"])]
        old = original[(row["league"], row["id"])]
        assert old["market_binding"] == row["market_binding"]
        assert old["prob"] == row["arms"]["baseline"]["prob"]
        assert row["package_sha256"] == p["sha256"]
        raw_probability = infer(p["enhanced_model"], values)
        counts = Counter(by_id[(row["league"], i)]["label"] for i in p["training_ids"])
        prior = [(counts[i]+1)/(len(p["training_ids"])+3) for i in range(3)]
        assert all(abs(x-y) < 1e-14 for x, y in zip(prior, old["prior"]))
        expected = {"baseline": old["prob"],
                    "fusion": transform(old["model_prob"], prior, p["simple_tuning"]),
                    "features": transform(raw_probability, prior, p["enhanced_tuning"])}
        score_model = p["score_model"]
        sx = [1] + [(v-m)/s for v, m, s in zip(values[6:10], score_model["means"], score_model["scales"])]
        lambdas = [math.exp(max(-3, min(2.3, math.log(values[4+i]) +
            sum(w*v for w, v in zip(score_model["coefficients"][i], sx))))) for i in range(2)]
        for arm, rho in (("poisson", 0), ("dc", p["rho_tuning"]["rho"])):
            probs, low, actual_score, used_rho = score(lambdas, rho, row["goals"])
            expected[arm] = probs
            stored = row["arms"][arm]
            max_score = max(max_score, abs(low-stored["low_draw_prob"]),
                            max(abs(x-y) for x, y in zip(lambdas, stored["lambdas"])))
            assert abs(used_rho-stored["rho"]) < 1e-14
            if row["market_binding"]["passed"]:
                eligible_score_probs[(row["id"], row["league"], arm)] = actual_score
        w = p["full_score_weight"]
        expected["full"] = [w*x+(1-w)*y for x, y in zip(expected["dc"], expected["features"])]
        for arm, values in expected.items():
            max_probability = max(max_probability, max(abs(x-y) for x, y in zip(values, row["arms"][arm]["prob"])))
            assert all(math.isfinite(x) and x >= 0 for x in values) and abs(sum(values)-1) < 1e-11
    selected = [r for r in predictions if r["market_binding"]["passed"]]
    for arm, reported in summary["arms"].items():
        pairs = [(r["arms"][arm]["prob"], r["label"]) for r in selected]
        assert sum(max(range(3), key=lambda i: p[i]) == y for p, y in pairs) == reported["top1_hits"]
        assert round(mean([-math.log(max(p[y], 1e-12)) for p, y in pairs]), 6) == reported["nll"]
        assert round(mean([sum((p[i]-int(i == y))**2 for i in range(3)) for p, y in pairs]), 6) == reported["brier"]
        tp = sum(y == 1 and p[1] == max(p) for p, y in pairs)
        fp = sum(y != 1 and p[1] == max(p) for p, y in pairs)
        assert (tp, fp) == (reported["draw_tp"], reported["draw_fp"])
        if arm in ("poisson", "dc"):
            nll = mean([-math.log(max(1e-15, eligible_score_probs[(r["id"], r["league"], arm)]))
                        for r in selected])
            assert abs(nll-reported["score_nll"]) < 1e-12
    assert max_feature < 1e-12 and max_probability < 1e-11 and max_score < 1e-11
    return {"passed": True, "raw_finished": sum(map(len, raw_rows.values())),
            "predictions": len(predictions), "three_market_count": len(selected), "packages": len(packages),
            "max_feature_difference": max_feature, "max_probability_difference": max_probability,
            "max_score_difference": max_score, "same_day_dependency_violations": 0,
            "baseline_preserved": True, "six_arm_metrics_independently_recomputed": True,
            "scope": "raw feature equations, provenance, stored artifact inference and metrics; not an independent optimizer implementation"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--baseline-dir", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = verify(args.source_dir, args.baseline_dir, args.output)
    (Path(args.output) / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
