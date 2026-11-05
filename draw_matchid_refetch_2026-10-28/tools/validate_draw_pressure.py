"""League-independent paired-price research with strictly dated expanding folds.

Historical refetches are comparison evidence only. Every fit uses the original
audited prematch sample, with non-draw controls and whole-day exclusion.
"""

import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[2]/"europe_leagues"
sys.path.insert(0, str(ROOT))
from domain.draw_market_model import KEYS, LEAGUES, features, pattern
from domain.draw_classifier import fit, predict, outcome_probabilities
from domain.draw_research import design, euro, logit, sigmoid
from domain.adjustment_ledger import AdjustmentLedger
from scripts.validate_draw_market_model import build, measure

PRESSURE_KEYS = ("market_draw_logit", "market_gap", "total_line", "handicap_depth",
                 "low_balanced", "paired_draw_change", "paired_balance_change",
                 "draw_cut_fraction", "favorite_water_change",
                 "favorite_water_rise_fraction", "under_support_change")
ARMS = {"current": KEYS, "movement_scaled": KEYS, "paired_pressure": PRESSURE_KEYS}
SMALL_SCALE_KEYS = ("paired_draw_change", "paired_balance_change",
                    "low_balance_water_interaction", "under_support_change")


def paired_features(snapshot):
    market, values, audit = features(snapshot)
    rows, seen = [], set()
    for r in snapshot["欧赔"].get("companies") or []:
        company = r.get("company")
        if not company or company in seen or company == "9均":
            continue
        seen.add(company)
        try:
            pi, pf = euro(r["initial"]), euro(r["final"])
            rows.append({"company": company, "initial": r["initial"], "final": r["final"],
                         "draw_delta": pf[1]-pi[1],
                         "balance_delta": abs(pi[0]-pi[2])-abs(pf[0]-pf[2]),
                         "draw_odds_delta": float(r["final"]["draw"])-float(r["initial"]["draw"])})
        except (KeyError, TypeError, ValueError):
            continue
    values["paired_balance_change"] = median([r["balance_delta"] for r in rows]) if len(rows) >= 3 else None
    values["draw_cut_fraction"] = sum(r["draw_odds_delta"] < 0 for r in rows)/len(rows) if len(rows) >= 3 else None
    supports = []
    seen = set()
    from domain.market_water import normalize_water_pair
    for r in snapshot["大小球"].get("companies") or []:
        c = r.get("company")
        if not c or c in seen:
            continue
        seen.add(c)
        try:
            initial, final = r["initial"], r["final"]
            if (float(initial["line"]) != float(final["line"])
                    or not all(b.get("format") or b.get("water_format") for b in (initial, final))):
                continue
            a = normalize_water_pair(initial, ("over", "under"))
            b = normalize_water_pair(final, ("over", "under"))
            if not a["available"] or not b["available"] or a["format"] != b["format"]:
                continue
            def under(p):
                return (1/p["under_decimal"])/(1/p["under_decimal"]+1/p["over_decimal"])
            supports.append(under(b)-under(a))
        except (KeyError, TypeError, ValueError):
            continue
    values["under_support_change"] = median(supports) if len(supports) >= 3 else None
    audit["same_line_totals_n"] = len(supports)
    return values, audit, rows


def fit_scaled(rows, league, cutoff, keys):
    artifact = fit(rows, league=league, cutoff=cutoff, feature_keys=keys)
    if artifact is None:
        return None
    train = sorted([r for r in rows if r["league"] == league and r["date"] < cutoff],
                   key=lambda r: (r["date"], r["id"]))
    scales = []
    for k, center, old in zip(keys, artifact["centers"], artifact["scales"]):
        values = [r["features"][k] for r in train if r["features"].get(k) is not None]
        scales.append(max(.005, math.sqrt(sum((v-center)**2 for v in values)/len(values)))
                      if values and k in SMALL_SCALE_KEYS else old)
    xs = [design(r["features"], keys, artifact["centers"], scales) for r in train]
    counts = Counter(r["y"] == 1 for r in train)
    beta = [logit((counts[True]+1)/(len(train)+2)), *([0.]*(len(xs[0])-1))]
    for step in range(240):
        grad = [0.]*len(beta)
        for r, x in zip(train, xs):
            err = sigmoid(sum(b*v for b, v in zip(beta, x)))-int(r["y"] == 1)
            for j, v in enumerate(x):
                grad[j] += err*v
        rate = .20/math.sqrt(1+step/40)
        beta = [b-rate*(g/len(train)+(.15*b if j else 0.))
                for j, (b, g) in enumerate(zip(beta, grad))]
    return {**artifact, "beta": beta, "scales": scales,
            "research_scaling_floor": {k: .005 for k in SMALL_SCALE_KEYS if k in keys}}


def apply(row, p, train):
    prior = [r for r in train if pattern(r["features"]) == pattern(row["features"])]
    misses = sum(max(range(3), key=r["market"].__getitem__) != r["y"] for r in prior)
    eligible = len(prior) >= 3 and misses/len(prior) >= .45
    ledger = AdjustmentLedger(dict(zip(("home_win", "draw", "away_win"), row["baseline"])))
    if eligible:
        after, entry = ledger.apply(
            stage="draw_pressure_research", candidate=dict(zip(("home_win", "draw", "away_win"), p)),
            source_group="draw_market_model", independent=False,
            allow_flip=max(range(3), key=p.__getitem__) == 1, allowed_flip_target="draw")
    else:
        after, entry = ledger.current, {"accepted": False, "reason": "pattern_evidence_insufficient"}
    return list(after.values()), entry


def conditions(f):
    low = bool(f["low_balanced"])
    cut = f.get("draw_cut_fraction")
    water = f.get("favorite_water_change")
    balance = f.get("paired_balance_change")
    return {"low_total_balanced": low,
            "low_balanced_draw_cut": low and cut is not None and cut >= .60,
            "low_balanced_favorite_rise": low and water is not None and water >= .10,
            "low_balanced_balance_improves": low and balance is not None and balance > 0,
            "draw_cut_alone": cut is not None and cut >= .60,
            "favorite_rise_alone": water is not None and water >= .10}


def summaries(rows):
    out = {}
    for league in ("all", *LEAGUES):
        cohort = rows if league == "all" else [r for r in rows if r["league"] == league]
        out[league] = {}
        for arm in ("baseline", "market", *ARMS):
            measured = measure(cohort, arm)
            before = lambda r: max(range(3), key=r["current"].__getitem__)
            after = lambda r: max(range(3), key=r[arm].__getitem__)
            measured["rescued_vs_current"] = sum(before(r) != r["y"] and after(r) == r["y"] for r in cohort)
            measured["damaged_vs_current"] = sum(before(r) == r["y"] and after(r) != r["y"] for r in cohort)
            out[league][arm] = measured
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    rows, excluded = build(args.evidence)
    cards = []
    for r in rows:
        path = args.evidence/(r["external_id"]+".json")
        d = json.loads(path.read_text())
        values, audit, quotes = paired_features(d["snapshot_payloads"]["audited_market"])
        r.update(features=values, paired_audit=audit)
        cards.append({**r, "home": d["home"], "away": d["away"], "score": d["score"],
                      "company_quotes": quotes, "conditions": conditions(values)})
    (args.output/"paired_evidence.json").write_text(json.dumps(cards, ensure_ascii=False, indent=2))
    pattern_stats = {}
    for league in LEAGUES:
        cohort = [r for r in cards if r["league"] == league]
        stats = {}
        for name in conditions(cohort[0]["features"]) if cohort else []:
            selected = [r for r in cohort if r["conditions"][name]]
            hits = sum(r["y"] == 1 for r in selected)
            controls = [r for r in cohort if not r["conditions"][name]]
            stats[name] = {"n": len(selected), "draws": hits,
                           "draw_rate": hits/len(selected) if selected else None,
                           "non_draws": len(selected)-hits,
                           "control_n": len(controls),
                           "control_draw_rate": sum(r["y"] == 1 for r in controls)/len(controls) if controls else None,
                           "match_ids": [r["external_id"] for r in selected],
                           "counterexamples": [r["external_id"] for r in selected if r["y"] != 1]}
        pattern_stats[league] = stats
    (args.output/"common_factors.json").write_text(json.dumps(pattern_stats, ensure_ascii=False, indent=2))
    evaluated, folds = [], []
    for league in LEAGUES:
        cohort = [r for r in rows if r["league"] == league]
        for day in sorted({r["date"] for r in cohort}):
            artifacts = {arm: fit(cohort, league=league, cutoff=day, feature_keys=keys)
                         if arm == "current" else fit_scaled(cohort, league, day, keys)
                         for arm, keys in ARMS.items()}
            if any(a is None for a in artifacts.values()):
                continue
            prior = [r for r in cohort if r["date"] < day]
            batch = []
            for row in (r for r in cohort if r["date"] == day):
                r = dict(row)
                for arm, artifact in artifacts.items():
                    assert artifact["training_max_date"] < day
                    q = predict(row["features"], artifact, league=league, cutoff=day)
                    p = outcome_probabilities(q, row["baseline"])
                    r[arm], entry = apply(row, p, prior)
                    r[arm+"_raw"], r[arm+"_ledger"] = p, entry
                batch.append(r)
            evaluated.extend(batch)
            folds.append({"league": league, "date": day, "artifacts": artifacts})
        print("VALIDATED", league, len([r for r in evaluated if r["league"] == league]), flush=True)
    summary = {"mode": "retrospective_expanding_walk_forward", "training_n": len(rows),
               "excluded": excluded, "by_league": summaries(evaluated),
               "refetch_used_for_training": False,
               "acceptance": "Research arms require independent prospective evidence and full-chain validation before promotion"}
    for name, value in (("pressure_metrics", summary), ("pressure_predictions", evaluated),
                        ("pressure_folds", folds)):
        (args.output/(name+".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2))
    fields = ("id", "external_id", "league", "date", "y", *ARMS)
    with (args.output/"pressure_predictions.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for r in evaluated:
            writer.writerow({k: r[k] for k in fields})
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
