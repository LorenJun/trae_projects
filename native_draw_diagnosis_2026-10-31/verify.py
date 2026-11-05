"""Independent input, temporal-boundary and probability recomputation."""
import hashlib
import json
import math
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path("/Users/bytedance/trae_projects")
OUT = Path(__file__).resolve().parent
SOURCE = ROOT / "admission_source_completion_2026-10-31/native_features"
codes = {"EPL": "premier_league", "La_liga": "la_liga", "Serie_A": "serie_a",
         "Bundesliga": "bundesliga", "Ligue_1": "ligue_1"}
raw_rows = {}
for code, league in codes.items():
    raw_rows[league] = []
    for r in json.loads((SOURCE / (code + ".raw")).read_text())["dates"]:
        if r["isResult"] is not True:
            continue
        day = (datetime.fromisoformat(r["datetime"]) + timedelta(hours=8)).date().isoformat()
        if day >= "2026-10-31":
            continue
        raw_rows[league].append({"id": str(r["id"]), "date": day,
                                "home_id": str(r["h"]["id"]), "away_id": str(r["a"]["id"]),
                                "xg": [float(r["xG"]["h"]), float(r["xG"]["a"])],
                                "goals": [int(r["goals"]["h"]), int(r["goals"]["a"])]})
by_id = {r["id"]: r for rs in raw_rows.values() for r in rs}
rows = json.loads((OUT / "hurdle_predictions.json").read_text())
structured = {(r["league"], r["date"]): r for r in
              json.loads((OUT / "research_packages.json").read_text())}
hurdle = {(r["league"], r["date"]): r for r in json.loads((OUT / "hurdle_packages.json").read_text())}
max_feature_diff = max_probability_diff = 0.
for row in rows:
    raw = by_id[row["id"]]
    assert row["date"] == raw["date"] and row["goals"] == raw["goals"] and row["xg"] == raw["xg"]
    features = []
    history = {}
    for side in ("home", "away"):
        team = row[side + "_id"]
        history[side] = [r for r in raw_rows[row["league"]]
                         if r["date"] < row["date"] and team in (r["home_id"], r["away_id"])]
        assert set(row["history_ids"][side]) == {r["id"] for r in history[side]}
        for direction in (0, 1):
            features.append(sum(r["xg"][(0 if r["home_id"] == team else 1) ^ direction]
                                for r in history[side]) / len(history[side]))
    max_feature_diff = max(max_feature_diff, max(abs(a - b) for a, b in zip(features, row["features"])))
    past = [r for r in raw_rows[row["league"]] if r["date"] < row["date"]]
    hpmean = sum(r["xg"][0] for r in past) / len(past)
    apmean = sum(r["xg"][1] for r in past) / len(past)
    mean = (hpmean + apmean) / 2
    shrunk = []
    for side, offset in [("home", 0), ("away", 2)]:
        n = len(history[side])
        shrunk.extend((n * v + 5 * mean) / (n + 5) for v in features[offset:offset + 2])
    h = (shrunk[0] + shrunk[3]) / 2 * hpmean / mean
    a = (shrunk[2] + shrunk[1]) / 2 * apmean / mean
    probs = [0., 0., 0.]
    for i in range(41):
        for j in range(41):
            mass = math.exp(-h - a) * h ** i / math.factorial(i) * a ** j / math.factorial(j)
            probs[0 if i > j else 1 if i == j else 2] += mass
    probs = [p / sum(probs) for p in probs]
    max_probability_diff = max(max_probability_diff, max(abs(x - y) for x, y in zip(probs, row["poisson_xg"])))
    lh, la = (features[0] + features[3]) / 2, (features[2] + features[1]) / 2
    model = structured[(row["league"], row["date"])]["structured_research_model"]
    xs = features + [abs(lh - la), (lh - la) ** 2, (lh + la) ** 2]
    standardized = [1.] + [(x - m) / s for x, m, s in zip(xs, model["means"], model["scales"])]
    logits = [sum(x * w for x, w in zip(standardized, ws)) for ws in model["weights"]]
    exps = [math.exp(x - max(logits)) for x in logits]
    p = [x / sum(exps) for x in exps]
    max_probability_diff = max(max_probability_diff, max(abs(x - y) for x, y in zip(p, row["structured_xg"])))
    prior = (sum(r["goals"][0] == r["goals"][1] for r in past) + 1) / (len(past) + 3)
    rates = [(sum(r["goals"][0] == r["goals"][1] for r in hist) + 5 * prior) / (len(hist) + 5)
             for hist in history.values()]
    draw_x = [abs(lh - la), lh + la, (lh - la) ** 2, sum(rates) / 2]
    assert max(abs(x - y) for x, y in zip(draw_x, row["hurdle_features"])) < 1e-12
    binary = hurdle[(row["league"], row["date"])]
    assert binary["training_max_day"] < row["date"]
    xs = [1.] + [(x - m) / s for x, m, s in zip(draw_x, binary["means"], binary["scales"])]
    pd = 1 / (1 + math.exp(-max(-50, min(50, sum(x * w for x, w in zip(xs, binary["weights"]))))))
    p = [(1 - pd) * probs[0] / (probs[0] + probs[2]), pd,
         (1 - pd) * probs[2] / (probs[0] + probs[2])]
    max_probability_diff = max(max_probability_diff, max(abs(x - y) for x, y in zip(p, row["hurdle_draw"])))
    for identity in structured[(row["league"], row["date"])]["training_ids"] + binary["training_ids"]:
        assert by_id[identity]["date"] < row["date"]

eligible = [r for r in rows if r["market_binding"]["passed"]]
diagnosis = json.loads((OUT / "diagnosis.json").read_text())
followup = json.loads((OUT / "hurdle_diagnosis.json").read_text())
verified_metrics = {}
for key in ["prob", "model_prob", "flat_draw_boost", "structured_xg", "poisson_xg", "hurdle_draw"]:
    hits = sum(max(range(3), key=lambda k: r[key][k]) == r["label"] for r in eligible)
    nll = -sum(math.log(r[key][r["label"]]) for r in eligible) / len(eligible)
    brier = sum(sum((r[key][k] - (k == r["label"])) ** 2 for k in range(3)) for r in eligible) / len(eligible)
    expected = followup["summary"] if key == "hurdle_draw" else diagnosis["summary"][key]
    assert hits == expected["top1_hits"] and abs(nll - expected["nll"]) < 1e-6
    assert abs(brier - expected["brier"]) < 1e-6
    verified_metrics[key] = {"hits": hits, "nll": nll, "brier": brier}
assert max_feature_diff < 1e-12 and max_probability_diff < 1e-12
result = {"status": "passed", "independent_raw_reconstruction": len(by_id),
          "features_and_history_recomputed": len(rows), "probability_candidates_recomputed": 3,
          "max_feature_difference": max_feature_diff, "max_probability_difference": max_probability_diff,
          "same_day_leakage": 0, "metric_checks": verified_metrics,
          "draw_score_counts": dict(Counter(str(r["goals"]) for r in eligible if r["label"] == 1)),
          "file_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in OUT.glob("*.json") if p.name != "verification.json"},
          "script_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.glob("*.py")}}
(OUT / "verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
print(json.dumps(result, ensure_ascii=False, indent=2))
