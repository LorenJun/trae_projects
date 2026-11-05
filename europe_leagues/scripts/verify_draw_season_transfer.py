"""独立复算跨赛季特征、概率及按比赛日聚类的不确定性。"""
import argparse
from collections import defaultdict
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import random


def read(path):
    return json.loads(Path(path).read_text())


def mean(values):
    return sum(values)/len(values)


def ranks_auc(rows, index, direction):
    pairs = sorted((direction*r["signal_features"][index], r["label"] == 1) for r in rows)
    positives = sum(y for _, y in pairs)
    if not positives or positives == len(pairs):
        return None
    score, start = 0., 0
    while start < len(pairs):
        end = start+1
        while end < len(pairs) and pairs[end][0] == pairs[start][0]:
            end += 1
        score += ((start+1+end)/2)*sum(y for _, y in pairs[start:end])
        start = end
    return (score-positives*(positives+1)/2)/(positives*(len(pairs)-positives))


def interval(values):
    values = sorted(values)
    return [values[int((len(values)-1)*p)] for p in (.025, .975)]


def recompute_features(row, source):
    delta = 2 if row["season"] == "2025" else 1
    old = [r for r in source if r["league"] == row["league"] and r["season"] == row["season"]
           and (date.fromisoformat(row["date"])-date.fromisoformat(r["date"])).days >= delta]
    denominators = [max(.3, mean([r["xg"][s] for r in old])) for s in (0, 1)]
    totals, low = sum(denominators), mean([int(sum(r["goals"]) <= 2) for r in old])
    states, histories = [], []
    for venue_side, team in enumerate((row["home_id"], row["away_id"])):
        games = [(r, int(r["away_id"] == team)) for r in old
                 if team == r["home_id"] or team == r["away_id"]]
        recent = games[-5:]
        venue = [(r, s) for r, s in games if s == venue_side]
        attack, defense = [mean([r["xg"][s ^ against] for r, s in games]) for against in (0, 1)]
        venue_rates = [(sum(r["xg"][s ^ against] for r, s in venue)+4*base)/(len(venue)+4)
                       for against, base in enumerate((attack, defense))]
        recent_rates = [(sum(r["xg"][s ^ against] for r, s in recent)+4*base)/(len(recent)+4)
                        for against, base in enumerate((attack, defense))]
        finishing = (sum(r["goals"][s] for r, s in recent)+8)/(sum(r["xg"][s] for r, s in recent)+8)
        small = (sum(sum(r["goals"]) <= 2 for r, _ in recent)+4*low)/(len(recent)+4)
        pace = (mean([sum(r["xg"]) for r, _ in recent])-mean([sum(r["xg"]) for r, _ in games]))/totals
        states.append(venue_rates+recent_rates+[finishing, small, pace])
        histories.append([r["id"] for r, _ in games])
    h, a = states
    rates = [max(.15, min(5., h[0]*a[1]/denominators[0])),
             max(.15, min(5., a[0]*h[1]/denominators[1]))]
    current = [max(.15, h[2]*a[3]/denominators[0]), max(.15, a[2]*h[3]/denominators[1])]
    difference = abs(math.log(rates[0]/rates[1]))
    return [sum(rates), difference, (h[6]+a[6])/2,
            math.log(h[4]*a[4])/2, abs(math.log(h[4]/a[4])),
            (h[5]+a[5])/2, abs(math.log(current[0]/current[1]))-difference], histories, old


def run(folder):
    old, current = read(folder/"old_features.json"), read(folder/"current_features.json")
    predictions, packages = read(folder/"predictions.json"), read(folder/"packages.json")
    coverage, verified = read(folder/"coverage.json"), read(folder/"verification.json")
    # 原始本地引用复读；不把生成特征当作旧赛果证据。
    raw_old = []
    for league, info in coverage.items():
        xg, fixture = [read(path) for path in info["source_paths"]]
        teams, aliases = xg["historical_seasons"]["2025"], info["local_name_variants"]
        for row in old:
            if row["league"] != league:
                continue
            f = fixture["fixtures"][row["fixture_pointer"]]
            pair = [teams[aliases.get(f[key], f[key])]["matches"][pointer]
                    for key, pointer in zip(("home", "away"), row["xg_pointers"])]
            assert row["goals"] == [f["home_goals"], f["away_goals"]]
            assert row["xg"] == [pair[0]["xg_for"], pair[1]["xg_for"]]
            assert pair[0]["xga"] == pair[1]["xg_for"] and pair[1]["xga"] == pair[0]["xg_for"]
        # 所有配对行包括初期未达特征门的行，由赛程与双方逐场记录独立重建。
        for i, f in enumerate(fixture["fixtures"]):
            candidates = [[m for m in teams.get(aliases.get(f[key], f[key]), {}).get("matches", [])
                           if m["date"] == f["date"] and m["h_a"] == side]
                          for key, side in (("home", "h"), ("away", "a"))]
            if any(len(ms) != 1 for ms in candidates):
                continue
            h, a = [ms[0] for ms in candidates]
            assert [h["scored"], h["missed"]] == [f["home_goals"], f["away_goals"]]
            assert [a["scored"], a["missed"]] == [f["away_goals"], f["home_goals"]]
            raw_old.append({"id": f"local2025:{league}:{i}", "league": league, "season": "2025",
                            "date": f["date"], "home_id": aliases.get(f["home"], f["home"]),
                            "away_id": aliases.get(f["away"], f["away"]),
                            "goals": [h["scored"], a["scored"]],
                            "xg": [h["xg_for"], a["xg_for"]]})
    raw_current = []
    for path in verified["source_hashes"]:
        p = Path(path)
        assert hashlib.sha256(p.read_bytes()).hexdigest() == verified["source_hashes"][path]
        if p.suffix != ".raw":
            continue
        league = next(r["league"] for r in current if p.stem in {
            "premier_league": "EPL", "la_liga": "La_liga", "serie_a": "Serie_A",
            "bundesliga": "Bundesliga", "ligue_1": "Ligue_1"}[r["league"]])
        from datetime import datetime, timezone, timedelta
        for r in read(p)["dates"]:
            if r.get("isResult") is not True:
                continue
            day = datetime.fromisoformat(r["datetime"]).replace(tzinfo=timezone.utc).astimezone(
                timezone(timedelta(hours=8))).date().isoformat()
            if day >= "2026-10-31":
                continue
            raw_current.append({"id": str(r["id"]), "league": league, "season": "2026",
                                "date": day, "home_id": str(r["h"]["id"]), "away_id": str(r["a"]["id"]),
                                "goals": [int(r["goals"][s]) for s in ("h", "a")],
                                "xg": [float(r["xG"][s]) for s in ("h", "a")]})
    source = sorted(raw_old+raw_current, key=lambda r: (r["date"], r["id"]))
    maximum = 0.
    for row in old+current:
        # 原生日期同日内无顺序消费，因此排序差异不改变窗口。
        values, histories, previous = recompute_features(row, source)
        assert histories == row["history_dependencies"]
        assert {r["id"] for r in previous} == set(row["denominator_ids"])
        maximum = max(maximum, max(abs(a-b) for a, b in zip(values, row["signal_features"])))
    models = {(p["league"], p["date"]): p["models"] for p in packages}
    maximum_p = 0.
    for row in predictions:
        base = row["probabilities"]["reference"]
        for arm, model in models[(row["league"], row["date"])].items():
            z = model["beta"][0]+sum(b*(row["signal_features"][i]-m)/s for b, i, m, s in
                                    zip(model["beta"][1:], model["indices"], model["means"], model["scales"]))
            q = 1/(1+math.exp(-max(-40., min(40., z))))
            values = [(1-q)*base[0]/(base[0]+base[2]), q, (1-q)*base[2]/(base[0]+base[2])]
            maximum_p = max(maximum_p, max(abs(a-b) for a, b in zip(values, row["probabilities"][arm])))
    assert maximum < 1e-10 and maximum_p < 1e-10
    rng = random.Random(20261031)
    # 只对运行前固定的低节奏/实力差/转化率差给出定向AUC，不据新标签翻方向。
    signal_intervals = {}
    for league in coverage:
        signal_intervals[league] = {}
        for season, rows in (("2025", [r for r in old if r["league"] == league]),
                             ("2025_early", [r for r in old if r["league"] == league and r["date"] < "2025-10-31"]),
                             ("2026", [r for r in current if r["league"] == league])):
            groups = defaultdict(list)
            for r in rows:
                groups[r["date"]].append(r)
            days = list(groups)
            signal_intervals[league][season] = []
            for index in (0, 1, 4):
                samples = []
                for _ in range(1500):
                    draw = [r for d in rng.choices(days, k=len(days)) for r in groups[d]]
                    value = ranks_auc(draw, index, -1)
                    if value is not None:
                        samples.append(value)
                signal_intervals[league][season].append(
                    {"feature_index": index, "direction": "lower_predicts_draw",
                     "auc": ranks_auc(rows, index, -1), "ci95_day_cluster": interval(samples),
                     "n": len(rows), "draws": sum(r["label"] == 1 for r in rows)})
    cohort = [r for r in predictions if r["market_passed"]]
    daily = defaultdict(list)
    for r in cohort:
        daily[r["date"]].append(r)
    days = list(daily)
    bootstrap = {}
    def diff(row, arm):
        a, b, y = row["probabilities"][arm], row["probabilities"]["reference"], row["label"]
        return [int(max(range(3), key=a.__getitem__) == y)-int(max(range(3), key=b.__getitem__) == y),
                -math.log(a[y])+math.log(b[y]),
                sum((a[i]-int(i == y))**2-(b[i]-int(i == y))**2 for i in range(3))]
    for arm in ("current_only", "warm_structure", "warm_tempo", "warm_all", "blind_pool", "early_phase_warm"):
        aggregates = {d: [sum(diff(r, arm)[i] for r in daily[d]) for i in range(3)] for d in days}
        samples = []
        for _ in range(5000):
            selected = rng.choices(days, k=len(days))
            n = sum(len(daily[d]) for d in selected)
            samples.append([sum(aggregates[d][i] for d in selected)/n for i in range(3)])
        bootstrap[arm] = {"accuracy_delta_ci95": interval([s[0] for s in samples]),
                          "nll_delta_ci95": interval([s[1] for s in samples]),
                          "brier_delta_ci95": interval([s[2] for s in samples]),
                          "rescued": sum(diff(r, arm)[0] == 1 for r in cohort),
                          "damaged": sum(diff(r, arm)[0] == -1 for r in cohort)}
    result = {"feature_max_abs_diff": maximum, "probability_max_abs_diff": maximum_p,
              "source_hashes_verified": True, "independent_raw_old_rows": len(raw_old),
              "independent_raw_current_rows": len(raw_current),
              "bootstrap_seed": 20261031, "signal_bootstrap_replicates": 1500,
              "paired_bootstrap_replicates": 5000, "paired_days": len(days),
              "signals": signal_intervals, "paired_vs_reference": bootstrap,
              "production_activation": False}
    (folder/"independent_verification.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps({k: v for k, v in result.items() if k != "signals"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    run(parser.parse_args().source.resolve())
