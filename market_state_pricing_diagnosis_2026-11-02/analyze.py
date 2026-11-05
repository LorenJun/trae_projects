"""Reproducible descriptive audit; no fitting, production changes or outcome-selected rules."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
import copy
import hashlib
import json
import math
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import numpy as np
from scipy.stats import skellam

WORK = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(WORK / "europe_leagues"))
from domain.market_devig import power
from domain.market_water import normalize_water_pair
from domain.odds import parse_handicap_value
from domain.prediction_evidence import parse_time

BJ = ZoneInfo("Asia/Shanghai")
POLICY = {
    "purpose": "descriptive_market_state_pricing_audit_not_predictive_acceptance",
    "cohort": "257_existing_verified_three_market_targets",
    "state_window": 5, "trend_comparison": "preceding_5_same_season",
    "state_prior_matches": 5, "opponent_prior_matches": 5,
    "h2h_days": 730, "h2h_max_matches": 6, "h2h_minimum_for_flags": 2,
    "same_league": True, "strict_beijing_day_exclusion": True,
    "flags_fixed_before_outcome_summary": {
        "repricing_threshold_probability": .03,
        "favourite_opponent_adjusted_xgd_below": -.2,
        "favourite_recent_trend_below": -.4,
        "favourite_goals_minus_xg_above": .75,
        "market_minus_state_poisson_favourite_probability_above": .15,
    },
    "bootstrap": {"unit": "beijing_date", "iterations": 2000, "seed": 20261102},
    "h2h_cross_season_ids": "FotMob_native_ID_same_league_only",
    "rest": "league_matches_only_not_all_competitions",
    "fair_probability": "diagnostic_independent_Poisson_not_certified_fair_price",
    "market_path": "endpoint_pairs_not_timestamped_tick_series",
    "historical_collection_not_backdated": True,
    "holdout": False, "activation": False,
}


def read(p):
    return json.loads(p.read_text())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                      allow_nan=False) + "\n")


def avg(values):
    return math.fsum(values) / len(values) if values else None


def top(p):
    return max(range(3), key=p.__getitem__)


def orient(row, team):
    side = 0 if row["home_id"] == team else 1
    return {"id": row["id"], "date": row["date"], "kickoff": row["kickoff"],
            "venue": "home" if side == 0 else "away",
            "opponent": row["away_id"] if side == 0 else row["home_id"],
            "gf": row["goals"][side], "ga": row["goals"][1-side],
            "xf": row["xg"][side], "xa": row["xg"][1-side]}


def state_context(target, history):
    # Outcomes and xG of target, same-day or future matches never enter this function.
    prior = [r for r in history if r["league"] == target["league"]
             and r["season"] == target["season"] and r["date"] < target["date"]]
    by_team = defaultdict(list)
    for r in prior:
        for team in (r["home_id"], r["away_id"]):
            by_team[team].append(orient(r, team))
    mu = avg([v for r in prior for v in r["xg"]])
    home_mu, away_mu = avg([r["xg"][0] for r in prior]), avg([r["xg"][1] for r in prior])
    venue_gap = home_mu-away_mu
    strengths, attack, defense = {}, {}, {}
    for team, games in by_team.items():
        n = len(games)
        strengths[team] = math.fsum(
            g["xf"]-g["xa"]-(venue_gap if g["venue"] == "home" else -venue_gap)
            for g in games)/(n+5)
        attack[team] = (math.fsum(g["xf"] for g in games)+5*mu)/(n+5)
        defense[team] = (math.fsum(g["xa"] for g in games)+5*mu)/(n+5)
    result = {}
    for side, team in (("home", target["home_id"]), ("away", target["away_id"])):
        games = sorted(by_team[team], key=lambda r: (r["kickoff"], r["id"]))
        recent, previous = games[-5:], games[-10:-5]
        venue = [g for g in games if g["venue"] == side][-5:]
        def corrected(g):
            return g["xf"]-g["xa"]+strengths[g["opponent"]]-(
                venue_gap if g["venue"] == "home" else -venue_gap)
        # Opponent strength uses only history available at target cutoff, including
        # that past fixture; it is a retrospective state estimate, not past-match OOF.
        n = len(recent)
        a = (math.fsum(g["xf"]*mu/defense[g["opponent"]] for g in recent)
             +5*attack[team])/(n+5)
        d = (math.fsum(g["xa"]*mu/attack[g["opponent"]] for g in recent)
             +5*defense[team])/(n+5)
        result[side] = {
            "team_id": team, "season_matches": len(games), "recent_n": n,
            "recent_ids": [g["id"] for g in recent], "recent": recent,
            "previous_ids": [g["id"] for g in previous],
            "venue_n": len(venue), "venue_ids": [g["id"] for g in venue],
            "ppg": avg([3 if g["gf"] > g["ga"] else 1 if g["gf"] == g["ga"] else 0
                        for g in recent]),
            "gf": avg([g["gf"] for g in recent]), "ga": avg([g["ga"] for g in recent]),
            "xgf": avg([g["xf"] for g in recent]), "xga": avg([g["xa"] for g in recent]),
            "xgd": avg([g["xf"]-g["xa"] for g in recent]),
            "opponent_adjusted_xgd": avg([corrected(g) for g in recent]),
            "xgd_change": (avg([g["xf"]-g["xa"] for g in recent])-
                           avg([g["xf"]-g["xa"] for g in previous])) if previous else None,
            "finishing_excess": avg([g["gf"]-g["xf"] for g in recent]),
            "venue_xgd": avg([g["xf"]-g["xa"] for g in venue]),
            "rest_days_league_only": (parse_time(target["kickoff"])-
                                       parse_time(games[-1]["kickoff"])).total_seconds()/86400,
            "league_matches_last14d": sum(
                parse_time(target["kickoff"])-parse_time(g["kickoff"]) <= timedelta(days=14)
                for g in games),
            "shrunk_adjusted_attack": a, "shrunk_adjusted_defense": d,
        }
    lh = home_mu * result["home"]["shrunk_adjusted_attack"]/mu * result["away"]["shrunk_adjusted_defense"]/mu
    la = away_mu * result["away"]["shrunk_adjusted_attack"]/mu * result["home"]["shrunk_adjusted_defense"]/mu
    p = [float(skellam.sf(0, lh, la)), float(skellam.pmf(0, lh, la)),
         float(skellam.cdf(-1, lh, la))]
    result["pricing"] = {"lambda": [lh, la], "probability": p,
                         "league_mu": mu, "league_home_xg": home_mu,
                         "league_away_xg": away_mu}
    result["denominator_ids"] = sorted(r["id"] for r in prior)
    h2h = [r for r in history if r["league"] == target["league"]
           and r["date"] < target["date"]
           and parse_time(target["kickoff"])-parse_time(r["kickoff"]) <= timedelta(days=730)
           and {r["home_id"], r["away_id"]} == {target["home_id"], target["away_id"]}]
    h2h = sorted(h2h, key=lambda r: (r["kickoff"], r["id"]), reverse=True)[:6]
    oriented = [orient(r, target["home_id"]) for r in h2h]
    result["h2h"] = {"n": len(h2h), "matches": oriented,
                     "home_wins": sum(g["gf"] > g["ga"] for g in oriented),
                     "draws": sum(g["gf"] == g["ga"] for g in oriented),
                     "away_wins": sum(g["gf"] < g["ga"] for g in oriented),
                     "home_xgd": avg([g["xf"]-g["xa"] for g in oriented])}
    return result


def euro(p):
    return power([float(p[k]) for k in ("home", "draw", "away")])


def line(p):
    numeric = parse_handicap_value(p.get("handicap_value"))
    return numeric if numeric is not None else parse_handicap_value(p.get("handicap_text"))


def market_context(row):
    snap = row["market_snapshot"]
    e, a, o = (snap[k] for k in ("欧赔", "亚值", "大小球"))
    initial, final = euro(e["initial"]), euro(e["final"])
    fav = 0 if final[0] >= final[2] else 2
    paired = []
    for company in e.get("companies", []):
        try:
            pi, pf = euro(company["initial"]), euro(company["final"])
            paired.append({"company": company["company"], "initial": pi,
                           "final": pf, "delta_favourite": pf[fav]-pi[fav]})
        except (ValueError, KeyError, TypeError):
            pass
    ah = []
    for company in a.get("companies", []):
        ci, cf = company.get("initial", {}), company.get("final", {})
        li, lf = line(ci), line(cf)
        if li is None or lf is None:
            continue
        price = None
        if li == lf:
            wi = normalize_water_pair(ci, ("home_water", "away_water"))
            wf = normalize_water_pair(cf, ("home_water", "away_water"))
            if wi["available"] and wf["available"]:
                price = wf["home_water_prob"]-wi["home_water_prob"]
        ah.append({"company": company["company"], "initial_line": li, "final_line": lf,
                   "home_support_line_change": li-lf,
                   "same_line_home_price_probability_change": price})
    timestamp = parse_time(snap["captured_at"])
    pre = timestamp < parse_time(row["kickoff"])
    return {
        "initial": initial, "final": final, "initial_odds": e["initial"],
        "final_odds": e["final"], "favourite": fav,
        "favourite_probability_change": final[fav]-initial[fav],
        "paired_euro": paired, "paired_euro_n": len(paired),
        "paired_euro_favourite_probability_change": avg([x["delta_favourite"] for x in paired]),
        "paired_euro_favourite_probability_std": float(np.std(
            [x["final"][fav] for x in paired])) if paired else None,
        "paired_ah": ah,
        "asian_home_support_line_change": line(a["initial"])-line(a["final"]),
        "asian_initial_line": line(a["initial"]), "asian_final_line": line(a["final"]),
        "totals_initial_line": float(o["initial"]["line"]),
        "totals_final_line": float(o["final"]["line"]),
        "totals_line_change": float(o["final"]["line"])-float(o["initial"]["line"]),
        "kelly_available": bool(snap["凯利"].get("parsed")),
        "captured_at": snap["captured_at"], "capture_before_kickoff": pre,
        "minutes_to_kickoff": (parse_time(row["kickoff"])-timestamp).total_seconds()/60,
        "historical_binding_prematch_claim": row["market_binding"].get("historical_prematch_capture_proven"),
    }


def flags(row):
    m, s = row["market"], row["state"]
    fav = m["favourite"]
    side = "home" if fav == 0 else "away"
    f = s[side]
    opp = s["away" if side == "home" else "home"]
    contra = f["opponent_adjusted_xgd"]-opp["opponent_adjusted_xgd"] < -.2
    support = m["favourite_probability_change"] >= .03
    trend = f["xgd_change"] is not None and f["xgd_change"] < -.4
    sign = 1 if fav == 0 else -1
    ah_support = sign*m["asian_home_support_line_change"] > 0
    ah_against = sign*m["asian_home_support_line_change"] < 0
    h = s["h2h"]
    wins = h["home_wins" if fav == 0 else "away_wins"]
    return {
        "all": True,
        "euro_supports_favourite_3pp": support,
        "euro_against_favourite_3pp": m["favourite_probability_change"] <= -.03,
        "state_against_favourite": contra,
        "state_supports_favourite": not contra,
        "repricing_support_state_against": support and contra,
        "repricing_support_state_support": support and not contra,
        "favourite_recent_xgd_deteriorates": trend,
        "favourite_finishing_excess": f["finishing_excess"] > .75,
        "state_poisson_market_gap_15pp": m["final"][fav]-s["pricing"]["probability"][fav] > .15,
        "euro_support_asian_retreat": support and ah_against,
        "euro_support_asian_deepen": support and ah_support,
        "h2h_at_least2_no_favourite_win": h["n"] >= 2 and wins == 0,
        "h2h_at_least2_favourite_win": h["n"] >= 2 and wins > 0,
        "h2h_sparse": h["n"] < 2,
        "capture_prematch": m["capture_before_kickoff"],
        "capture_postmatch_or_inplay": not m["capture_before_kickoff"],
    }


def wilson(hits, n):
    if not n:
        return None
    p, z = hits/n, 1.959963984540054
    center = (p+z*z/(2*n))/(1+z*z/n)
    width = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return [center-width, center+width]


def summary(rows):
    if not rows:
        return {"n": 0}
    hit = sum(r["correct"] for r in rows)
    confidence = avg([max(r["baseline_probability"]) for r in rows])
    return {
        "n": len(rows), "hits": hit, "accuracy": hit/len(rows), "wilson95": wilson(hit, len(rows)),
        "mean_baseline_confidence": confidence,
        "accuracy_minus_baseline_confidence": hit/len(rows)-confidence,
        "true_draws": sum(r["label"] == 1 for r in rows),
        "underdog_wins": sum(r["label"] == 2-r["market"]["favourite"] for r in rows),
        "nll": avg([-math.log(r["baseline_probability"][r["label"]]) for r in rows]),
        "mean_favourite_repricing": avg([r["market"]["favourite_probability_change"] for r in rows]),
    }


def compare(rows, arm):
    p = [r[arm] for r in rows]
    return {"n": len(rows), "hits": sum(top(x) == r["label"] for x, r in zip(p, rows)),
            "nll": avg([-math.log(max(x[r["label"]], 1e-15)) for x, r in zip(p, rows)]),
            "brier": avg([sum((x[k]-int(r["label"] == k))**2 for k in range(3))
                          for x, r in zip(p, rows)])}


def run():
    paths = [WORK/"fotmob_market_score_verified_2026-11-02/training_rows.json",
             WORK/"fotmob_full_history_2026-11-02/facts.json",
             WORK/"market_draw_refinement_final_2026-11-02/predictions.json",
             WORK/"fotmob_direction_training_2026-11-02/raw_rows.json"]
    registration = {**POLICY, "sources": {str(p): sha(p) for p in paths},
                    "code_sha256": sha(Path(__file__))}
    save("registration.json", registration)
    targets, facts, predictions, existing_history = map(read, paths)
    history = [{
        "id": "fotmob:"+f["native_event_id"], "league": f["league"],
        "season": f["native_season"], "date": parse_time(f["kickoff"]).astimezone(BJ).date().isoformat(),
        "kickoff": f["kickoff"], "home_id": f["teams"]["home"]["team_id"],
        "away_id": f["teams"]["away"]["team_id"],
        "goals": [f["score"]["home"], f["score"]["away"]],
        "xg": [f["xg"]["home"], f["xg"]["away"]]} for f in facts]
    index = {r["id"]: r for r in history}
    assert len(index) == len(history)
    for r in existing_history:
        assert r == index[r["id"]]
    prediction_index = {r["id"]: r for r in predictions}
    assert set(prediction_index) == {r["id"] for r in targets}
    results, mutation_checks = [], 0
    for target in targets:
        assert all(target[k] == index[target["id"]][k] for k in index[target["id"]])
        state = state_context(target, history)
        market = market_context(target)
        assert np.max(np.abs(np.array(market["final"])-target["market_prior"])) < 1e-10
        row = {k: target[k] for k in ("id", "league", "date", "kickoff", "goals", "label")}
        row.update({"match_id": target["market_snapshot"]["match_id"],
                    "event": target["market_snapshot"]["event"],
                    "baseline_probability": prediction_index[target["id"]]["arms"]["original_a100"],
                    "market": market, "state": state,
                    "initial_probability": market["initial"], "final_probability": market["final"],
                    "poisson_probability": state["pricing"]["probability"]})
        row["correct"] = top(row["baseline_probability"]) == row["label"]
        row["flags"] = flags(row)
        results.append(row)
    # Check every target after changing every same-day and future result/xG.
    # State builder is deliberately independent of outcomes and xG in target itself.
    for league, day in sorted({(r["league"], r["date"]) for r in targets}):
        poisoned = [{**r, "goals": [19, 17], "xg": [11., 9.]} if
                    r["league"] == league and r["date"] >= day else r for r in history]
        for row in [r for r in results if r["league"] == league and r["date"] == day]:
            target = {**index[row["id"]], "goals": [99, 0], "xg": [99., .01]}
            assert state_context(target, poisoned) == row["state"]
            used = row["state"]["denominator_ids"]+[m["id"] for m in row["state"]["h2h"]["matches"]]
            assert all(index[k]["league"] == league and index[k]["date"] < day for k in used)
            mutation_checks += 1
    groups = {flag: summary([r for r in results if r["flags"][flag]])
              for flag in results[0]["flags"]}
    leagues = {league: {flag: summary([r for r in results if r["league"] == league and r["flags"][flag]])
                       for flag in results[0]["flags"]} for league in sorted({r["league"] for r in results})}
    buckets = {}
    for lo, hi in ((0, .4), (.4, .5), (.5, .6), (.6, .7), (.7, 1.01)):
        group = [r for r in results if lo <= max(r["baseline_probability"]) < hi]
        buckets[f"{lo:.1f}-{min(hi,1):.1f}"] = {
            flag: summary([r for r in group if r["flags"][flag]])
            for flag in ("all", "state_against_favourite", "state_supports_favourite")}
    comparisons = {}
    for subset, rows in (("all", results), ("prematch_captures", [r for r in results if r["market"]["capture_before_kickoff"]])):
        comparisons[subset] = {arm: compare(rows, arm) for arm in
                               ("initial_probability", "final_probability", "baseline_probability", "poisson_probability")}
        comparisons[subset]["initial_final_pair"] = {
            "new_hits": [r["id"] for r in rows if top(r["initial_probability"]) != r["label"] and top(r["final_probability"]) == r["label"]],
            "lost_hits": [r["id"] for r in rows if top(r["initial_probability"]) == r["label"] and top(r["final_probability"]) != r["label"]],
            "changed_top1": sum(top(r["initial_probability"]) != top(r["final_probability"]) for r in rows)}
    # Confidence-adjusted error contrast, clustered by date; descriptive, not causal.
    date_rows = defaultdict(list)
    for r in results:
        date_rows[r["date"]].append(r)
    days = sorted(date_rows)
    rng = np.random.default_rng(20261102)
    contrasts = []
    for _ in range(2000):
        sampled = [r for i in rng.integers(0, len(days), len(days)) for r in date_rows[days[i]]]
        yes = [r["correct"]-max(r["baseline_probability"]) for r in sampled if r["flags"]["state_against_favourite"]]
        no = [r["correct"]-max(r["baseline_probability"]) for r in sampled if not r["flags"]["state_against_favourite"]]
        if yes and no:
            contrasts.append(avg(yes)-avg(no))
    bootstrap = {"contrast": "state_against_minus_state_support_accuracy_minus_confidence",
                 "point": groups["state_against_favourite"]["accuracy_minus_baseline_confidence"]-
                          groups["state_supports_favourite"]["accuracy_minus_baseline_confidence"],
                 "date_cluster95": np.quantile(contrasts, [.025, .975]).tolist()}
    coverage = {
        "targets": len(results), "history": len(history), "history_existing_exact_matches": len(existing_history),
        "prematch_captures": groups["capture_prematch"]["n"],
        "postmatch_or_inplay_captures": groups["capture_postmatch_or_inplay"]["n"],
        "h2h_n_distribution": dict(sorted(Counter(r["state"]["h2h"]["n"] for r in results).items())),
        "recent_n_minimum": min(r["state"][s]["recent_n"] for r in results for s in ("home", "away")),
        "previous_window_missing_sides": sum(r["state"][s]["xgd_change"] is None for r in results for s in ("home", "away")),
        "venue_window_below3_sides": sum(r["state"][s]["venue_n"] < 3 for r in results for s in ("home", "away")),
        "kelly_available": sum(r["market"]["kelly_available"] for r in results),
        "paired_euro_minimum": min(r["market"]["paired_euro_n"] for r in results),
        "h2h_current_season_available": sum(any(index[m["id"]]["season"] == "2026" for m in r["state"]["h2h"]["matches"]) for r in results),
        "capture_claim_mismatches": sum(r["market"]["capture_before_kickoff"] != bool(r["market"]["historical_binding_prematch_claim"]) for r in results),
    }
    score_flags = ("state_against_favourite", "favourite_recent_xgd_deteriorates",
                   "favourite_finishing_excess", "state_poisson_market_gap_15pp",
                   "euro_support_asian_retreat", "h2h_at_least2_no_favourite_win")
    ordered = sorted(results, key=lambda r: (-sum(r["flags"][f] for f in score_flags), -max(r["baseline_probability"]), r["id"]))
    examples = []
    for wrong in [r for r in ordered if not r["correct"]][:8]:
        # A correct comparator is chosen by flags and confidence, without asserting
        # its existence proves a rule invalid; selection is explicitly illustrative.
        correct = min([r for r in results if r["correct"]], key=lambda r: (
            sum(wrong["flags"][f] != r["flags"][f] for f in score_flags),
            abs(max(wrong["baseline_probability"])-max(r["baseline_probability"]))))
        examples.append({"wrong_id": wrong["id"], "correct_comparator_id": correct["id"]})
    save("matches.json", results)
    save("summary.json", {"coverage": coverage, "groups": groups, "leagues": leagues,
                          "confidence_buckets": buckets, "comparisons": comparisons,
                          "bootstrap": bootstrap, "illustrative_pairs": examples})
    # Independent scalar readback: metrics and complete denominator.
    reread = read(OUT/"matches.json")
    assert {r["id"] for r in reread} == set(prediction_index)
    assert sum(top(r["baseline_probability"]) == r["label"] for r in reread) == 140
    for flag, stats in groups.items():
        subset = [r for r in reread if r["flags"][flag]]
        assert stats["n"] == len(subset)
        if subset:
            assert stats["hits"] == sum(top(r["baseline_probability"]) == r["label"] for r in subset)
    save("verification.json", {"status": "PASS_DESCRIPTIVE_AUDIT",
        "target_mutation_checks": mutation_checks,
        "same_league_date_folds": len({(r["league"], r["date"]) for r in results}),
        "existing_history_exact_readback": len(existing_history),
        "target_identity_readback": len(results), "denominator_unique": True,
        "source_hashes_unchanged": all(sha(p) == registration["sources"][str(p)] for p in paths),
        "production_qualification_claimed": False})
    print(json.dumps({"coverage": coverage, "groups": groups, "comparisons": comparisons,
                      "bootstrap": bootstrap}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run()
