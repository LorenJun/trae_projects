#!/usr/bin/env python3
"""只读比分影子验证：固定参数，联赛独立，严格排除同日历史。"""

import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from collectors.aliasing import load_team_alias_map, normalize_team_name
from domain.constants import resolve_home_advantage
from domain.features import TeamEWMALearning
from result_manager import ResultManager

LEAGUES = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")
PRIORS = dict(zip(LEAGUES, (2.8, 2.6, 2.6, 3.1, 2.6)))


def distribution(home, away):
    def pmf(rate):
        return [math.exp(-rate + k * math.log(rate) - math.lgamma(k + 1)) for k in range(16)]
    hp, ap = pmf(home), pmf(away)
    scores = {f"{h}-{a}": hp[h] * ap[a] for h in range(16) for a in range(16)}
    mass = sum(scores.values())
    scores = {s: p / mass for s, p in scores.items()}
    probs = [0., 0., 0.]
    for score, p in scores.items():
        h, a = map(int, score.split("-"))
        probs[0 if h > a else 2 if a > h else 1] += p
    return scores, probs


def team_rows(history, team):
    return sorted([
        {"gf": r["h"] if r["home"] == team else r["a"],
         "ga": r["a"] if r["home"] == team else r["h"],
         "venue": "home" if r["home"] == team else "away",
         "opponent": r["away"] if r["home"] == team else r["home"],
         "date": r["date"]}
        for r in history if team in (r["home"], r["away"])
    ], key=lambda r: r["date"], reverse=True)


def lambdas(history, home, away, league, weight, arm):
    baseline = (sum(r["h"] + r["a"] for r in history) + 20 * PRIORS[league]) / (len(history) + 20) / 2
    ha = resolve_home_advantage(league)
    hr, ar = team_rows(history, home), team_rows(history, away)
    def mean(rows, key):
        return (sum(r[key] for r in rows) + 5 * baseline) / (len(rows) + 5)
    bh = mean(hr, "gf") * mean(ar, "ga") / baseline * ha
    ba = mean(ar, "gf") * mean(hr, "ga") / baseline
    sample = min(len(hr[:5]), len(ar[:5]))
    if sample < 3:
        return bh, ba
    def recent(rows, key, venue):
        if arm == "venue_opponent_shadow":
            vr = [r for r in rows if r["venue"] == venue][:5]
            # 场地不足时回退全场地，不用未来场次补齐。
            selected = vr if len(vr) >= 3 else rows[:5]
            values = []
            for row in selected:
                prior = [r for r in history if r["date"] < row["date"]]
                opp = team_rows(prior, row["opponent"])
                expected = mean(opp, "ga" if key == "gf" else "gf")
                values.append(row[key] * max(.67, min(1.5, baseline / max(.15, expected))))
        else:
            selected = rows[:5]
            values = [r[key] for r in selected]
        if arm != "old_reverse_ewma":
            values.reverse()
        value = TeamEWMALearning._ewma(values, 2 / (len(values) + 1))
        return value
    rh = recent(hr, "gf", "home") * recent(ar, "ga", "away") / baseline * ha
    ra = recent(ar, "gf", "away") * recent(hr, "ga", "home") / baseline
    w = weight * min(1., sample / 5)
    return ((1-w)*bh + w*max(.15, min(rh, bh*2)),
            (1-w)*ba + w*max(.15, min(ra, ba*2)))


def evaluate(row, hl, al):
    scores, probs = distribution(max(.15, hl), max(.15, al))
    y = 0 if row["h"] > row["a"] else 2 if row["a"] > row["h"] else 1
    actual = f'{row["h"]}-{row["a"]}'
    ranked = sorted(scores, key=scores.get, reverse=True)
    return {"hit": int(max(range(3), key=lambda i: probs[i]) == y),
            "brier": sum((p-int(i == y))**2 for i, p in enumerate(probs)),
            "nll": -math.log(max(1e-12, probs[y])),
            "score_nll": -math.log(max(1e-12, scores.get(actual, 0))),
            "top3": int(actual in ranked[:3]), "top5": int(actual in ranked[:5]),
            "top10": int(actual in ranked[:10]),
            "over25_brier": (sum(p for s,p in scores.items() if sum(map(int,s.split("-"))) >= 3)
                             - int(row["h"] + row["a"] >= 3)) ** 2}


def summary(rows):
    n = len(rows)
    return {"n": n, **{k: round(sum(r[k] for r in rows)/n, 6) for k in rows[0]}} if n else {"n": 0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--as-of-date", default="2026-10-18")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    rm = ResultManager(str(repo))
    aliases = load_team_alias_map(str(repo))
    profiles = json.loads((repo/"config/league_model_profiles.json").read_text())
    source_hashes = {code: hashlib.sha256(Path(rm._teams_md_path(code)).read_bytes()).hexdigest() for code in LEAGUES}
    rows = []
    for row in rm._iter_teams_rows():
        pair = rm._parse_completed_score(row["score_text"])
        if row["league"] not in LEAGUES or not pair or row["match_date"] >= args.as_of_date:
            continue
        rows.append({"league": row["league"], "date": row["match_date"],
                     "home": normalize_team_name(row["league"], row["home_team"], aliases),
                     "away": normalize_team_name(row["league"], row["away_team"], aliases),
                     "h": pair[0], "a": pair[1], "match_id": row["match_id"]})
    output = {"mode": "score_only_shadow_not_formal_market_ab", "as_of_date": args.as_of_date,
              "cutoff": "history.date < target.date; opponent history.date < prior_fixture.date",
              "parameters": {"warmup": 20, "prior_matches": 20, "team_shrinkage": 5,
                             "priors": PRIORS, "selection": "fixed arms; no full-season tuning"},
              "source_hashes": source_hashes, "by_league": {}}
    for league in LEAGUES:
        fixtures = sorted([r for r in rows if r["league"] == league], key=lambda r: (r["date"],r["match_id"]))
        results = defaultdict(list)
        daily = []
        weight = min(.28, profiles[league]["lambda_recent_form_weight"])
        for row in fixtures:
            history = [r for r in fixtures if r["date"] < row["date"]]
            if len(history) < 20:
                continue
            record = {"match_id":row["match_id"],"date":row["date"],"history_n":len(history)}
            for arm in ("old_reverse_ewma", "chronological_ewma", "venue_opponent_shadow"):
                hl, al = lambdas(history,row["home"],row["away"],league,weight,arm)
                stats = evaluate(row, hl, al)
                results[arm].append(stats)
                record[arm] = stats
            daily.append(record)
        deltas = {}
        for arm in ("chronological_ewma", "venue_opponent_shadow"):
            deltas[arm] = {}
            for metric in ("hit","brier","nll","score_nll","top3","over25_brier"):
                differences = [b[metric]-a[metric] for a,b in zip(results["old_reverse_ewma"], results[arm])]
                n = len(differences)
                # 按比赛日聚合配对差值；同日样本视作同一簇。
                days = defaultdict(list)
                for record, difference in zip(daily,differences):
                    days[record["date"]].append(difference)
                average = sum(differences)/n if n else 0
                clusters = [sum(v)-len(v)*average for v in days.values()]
                g = len(clusters)
                se = math.sqrt(g/(g-1)*sum(v*v for v in clusters)/n**2) if g > 1 else 0
                deltas[arm][metric] = {"delta":round(average,6),"approx_day_cluster_95_interval":
                                     [round(average-1.96*se,6),round(average+1.96*se,6)]}
        output["by_league"][league] = {"scored_n":len(fixtures),"arms":{a:summary(v) for a,v in results.items()},
                                     "paired_deltas":deltas,"matches":daily,
                                     "deployment":"chronology correctness fix applied; venue/opponent remains shadow"}
        print(league, {a:summary(v) for a,v in results.items()}, flush=True)
    Path(args.output).write_text(json.dumps(output,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
