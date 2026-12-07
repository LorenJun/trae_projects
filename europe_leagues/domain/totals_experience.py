"""Prospective user-authorized league OU experience, frozen with each receipt."""
from collections import defaultdict
from copy import deepcopy
import math
import re

import numpy as np
from scipy.optimize import brentq
from scipy.special import logsumexp

from domain.market_quality import assess_full_real_market
from domain.paired_asian import _asian
from domain.prediction_evidence import parse_time
from scripts.research import research_league_totals_water as water

SCHEMA = "league_totals_experience_v1"
# group n, group winning stake share, complement winning stake share, latest date.
# Descriptive operator experience only, not prematch training/validation evidence.
SEEDS = {
    "premier_league": {
        "line_up_high_over": [10, 0., .5211267605633803, "2026-10-26"],
        "relative_up_line_up": [11, .18181818181818182, .4852941176470588, "2026-10-26"],
    },
    "la_liga": {
        "line_up_high_over": [15, .21428571428571427, .611764705882353, "2026-10-27"],
        "relative_down_same_over_support": [8, 0., .5979381443298969, "2026-10-27"],
    },
    "serie_a": {
        "relative_down_line_up": [13, .7692307692307693, .5512820512820513, "2026-10-30"],
        "home_support_line_up": [5, 1., .5729166666666666, "2026-10-30"],
    },
    "bundesliga": {
        "relative_up_line_up": [14, .42857142857142855, .5405405405405406, "2026-10-26"],
    },
    "ligue_1": {
        "home_support_line_up": [8, .7692307692307693, .41379310344827586, "2026-10-26"],
    },
}
POLICY = {
    "schema": SCHEMA, "enabled": True, "effective_at": "2026-11-09T19:56:27+08:00",
    "authorization": "user_direct_league_kelly_totals_experience_20261109",
    "maximum_migration": .005, "shrinkage_matches": 40,
    "history_scope": "same_league_consensus_descriptive_operator_experience",
    "source_sha256": "20894741fcb37eb30e449d665adab97c122536b52037b095fca8faf3d9c1b11b",
    "source": "_research_archive/round_totals_water_20261109/kelly_refetch_20261109/patterns.json",
    "minimum_pair_companies": 3, "sign_tolerance": 1e-8,
    "statistical_validation": False, "production_qualified": False, "seeds": SEEDS,
}
NAMES = {
    "line_up_high_over": "升盘＋大球高水",
    "relative_up_line_up": "相对平凯上升＋升盘",
    "relative_down_same_over_support": "相对平凯下降＋同线大球降水",
    "relative_down_line_up": "相对平凯下降＋升盘",
    "home_support_line_up": "欧赔主胜份额升＋主让加深＋升盘",
}


def policy():
    return deepcopy(POLICY)


def triplet(block, *, european=False):
    try:
        values = np.asarray([float(block[k]) for k in ("home", "draw", "away")])
        return values if np.isfinite(values).all() and (values > (1 if european else 0)).all() else None
    except (KeyError, TypeError, ValueError):
        return None


def paired_features(snapshot):
    """Same exact displayed label mapping as the study; never fuzzy company IDs."""
    norm = lambda x: re.sub(r"[\s*]+", "", str(x or "")).casefold()
    euro, kelly = defaultdict(list), defaultdict(list)
    for row in (snapshot.get("欧赔") or {}).get("companies") or []:
        name = (row.get("final") or {}).get("display_company") or row.get("company")
        euro[norm(name)].append(row)
    for row in (snapshot.get("凯利") or {}).get("companies") or []:
        kelly[norm(row.get("company"))].append(row)
    deltas, europe_deltas, names = [], [], []
    for name, rows in euro.items():
        ks = kelly.get(name) or []
        if not name or len(rows) != 1 or len(ks) != 1:
            continue
        e, k = rows[0], ks[0]
        if any(r.get("blocked") or r.get("verification_required") for r in (e, k)):
            continue
        blocks = [e.get("initial") or {}, e.get("final") or {},
                  k.get("initial") or {}, k.get("final") or {}]
        if any(b.get("blocked") or b.get("verification_required") for b in blocks):
            continue
        values = [triplet(b, european=i < 2) for i, b in enumerate(blocks)]
        if any(v is None for v in values):
            continue
        ei, ef, ki, kf = values
        pi, pf = 1/ei, 1/ef
        deltas.append(kf-ki)
        europe_deltas.append(pf/pf.sum()-pi/pi.sum())
        names.append(e["company"])
    if not names:
        return {"pair_matches": 0, "relative_draw": None, "home_probability_delta": None}
    kd = np.mean(deltas, axis=0)
    return {"pair_matches": len(names), "companies": names,
            "relative_draw": float(kd[1]-(kd[0]+kd[2])/2),
            "home_probability_delta": float(np.mean(europe_deltas, axis=0)[0])}


def matching(snapshot, line, quote, rules):
    values, evidence = water.water_features(snapshot["大小球"], line)
    features = paired_features(snapshot)
    eps = rules["sign_tolerance"]
    move = values["line_move"]
    complete_pairs = features["pair_matches"] >= rules["minimum_pair_companies"]
    relative = features["relative_draw"]
    asian = snapshot["亚值"]
    ai, af = (_asian(asian, phase, asian) for phase in ("initial", "final"))
    hits = {
        "line_up_high_over": move > eps and quote["over"] > 1.95,
        "relative_up_line_up": complete_pairs and relative > eps and move > eps,
        "relative_down_line_up": complete_pairs and relative < -eps and move > eps,
        "relative_down_same_over_support": (complete_pairs and relative < -eps
            and not values["same_line_missing"] and values["same_line_water"] > eps),
        "home_support_line_up": (complete_pairs and features["home_probability_delta"] > eps
            and ai is not None and af is not None and af[0] < 0 and af[0]-ai[0] < -eps and move > eps),
    }
    # At least three OU endpoint companies for the consensus rules, no single-row extrapolation.
    if len(evidence["paired"]) < 3:
        hits = dict.fromkeys(hits, False)
    return hits, {**features, "line_delta": move, "same_line_water": values["same_line_water"],
                  "same_line_missing": values["same_line_missing"],
                  "sample_count": len(evidence["paired"]), "source": "current_matched_company_endpoints"}


def adjust(projected, ou, probabilities, snapshot, target, as_of, score_package,
           *, experience_policy, matrix_prior):
    """Return coherent scores and OU while exactly preserving the existing 1X2."""
    rules = deepcopy(experience_policy)
    if rules.get("schema") != SCHEMA:
        raise ValueError("totals_experience_policy_schema_conflict")
    if matrix_prior is None or ou is None:
        raise ValueError("totals_experience_upstream_matrix_required")
    diag = {k: rules[k] for k in ("schema", "enabled", "effective_at", "maximum_migration",
                                  "history_scope", "statistical_validation", "production_qualified")}
    diag.update(applied=False, reason="no_matching_league_totals_experience", comparisons=[])
    if (not rules["enabled"] or parse_time(as_of) < parse_time(rules["effective_at"])):
        diag["reason"] = "totals_experience_not_yet_effective"
        return projected, ou, diag
    if (parse_time(as_of) >= parse_time(target["kickoff"])
            or snapshot.get("match_date") != target["date"]
            or parse_time(snapshot["captured_at"]) > parse_time(as_of)):
        diag["reason"] = "totals_experience_target_time_conflict"
        return projected, ou, diag
    if not assess_full_real_market(snapshot)["passed"]:
        diag["reason"] = "totals_experience_real_three_markets_required"
        return projected, ou, diag
    seeds = rules["seeds"].get(target["league"]) or {}
    if not seeds:
        return projected, ou, diag
    line = water.valid_line(ou["line"])
    quote = ou["quote"]
    if not quote.get("available"):
        raise ValueError("totals_experience_quote_missing")
    try:
        hits, features = matching(snapshot, line, quote, rules)
    except (ValueError, KeyError, TypeError):
        diag["reason"] = "totals_experience_matched_endpoints_missing"
        return projected, ou, diag
    diag["market_values"] = features
    requests = []
    for name, seed in seeds.items():
        if not hits.get(name):
            continue
        n, observed, control, latest = seed
        eligible = latest < target["date"]
        requested = max(-rules["maximum_migration"], min(rules["maximum_migration"],
                        (observed-control)*n/(n+rules["shrinkage_matches"]))) if eligible else 0.
        diag["comparisons"].append({
            "signal": name, "label": NAMES[name], "history_matches": n,
            "weight_eligible": eligible, "requested_delta": requested,
            "sample_mode": "user_authorized_descriptive_experience",
            "qualification_reason": "prior_date_operator_experience" if eligible else "same_day_or_future_seed",
        })
        if eligible:
            requests.append(requested)
    if not requests:
        return projected, ou, diag
    mean = ou["total_lambda"]
    before = ou["distributions"]["over"]["nonpush_stake_share"]
    delta = math.fsum(requests)/len(requests)
    desired = max(1e-6, min(1-1e-6, before+delta))
    if abs(desired-before) < 1e-12:
        return projected, ou, diag
    from scripts.research import research_joint_score_totals as joint
    from domain.league_clean_shot_runtime import project_matrix
    p = np.asarray(probabilities, dtype=float)
    if not np.isfinite(p).all() or (p <= 0).any() or abs(float(p.sum())-1) > 1e-9:
        raise ValueError("totals_experience_direction_probabilities_invalid")
    q = np.asarray(matrix_prior, dtype=float).copy()
    if (q.shape != joint.T.shape or not np.isfinite(q).all() or (q <= 0).any()
            or abs(float(q.sum())-1) > 1e-9
            or max(abs(float(q[joint.O == i].sum())-p[i]) for i in range(3)) > 1e-9
            or abs(float(q @ joint.T)-mean) > 1e-9):
        raise ValueError("totals_experience_upstream_matrix_conflict")
    parts = [line-.25, line+.25] if round(line*4) % 2 else [line]
    units = np.mean([np.sign(joint.T-part) for part in parts], axis=0)
    win, loss = np.maximum(units, 0), np.maximum(-units, 0)
    if abs(float(q @ win)/float(q @ (win+loss))-before) > 1e-9:
        raise ValueError("totals_experience_upstream_totals_conflict")
    logq = np.log(q)

    def matrix(beta):
        z = logq+beta*units
        out = np.empty_like(q)
        for i in range(3):
            mask = joint.O == i
            out[mask] = np.exp(z[mask]-logsumexp(z[mask]))*p[i]
        return out

    def objective(beta):
        r = matrix(beta)
        return float(r @ win)/(float(r @ win)+float(r @ loss))-desired

    beta = brentq(objective, -30, 30, xtol=1e-12)
    value = project_matrix(matrix(beta), p.tolist(), line, quote, {"totals_experience": features})
    scores, totals = value["score_projection"], value["totals_projection"]
    after = totals["distributions"]["over"]["nonpush_stake_share"]
    if abs(after-desired) > 1e-9 or abs(after-before) > rules["maximum_migration"]+1e-9:
        raise ValueError("totals_experience_probability_migration_conflict")
    scores["method"] = SCHEMA
    scores["recipe"] = score_package["model"]["recipe"]+"_totals_experience"
    totals["arm"] = SCHEMA
    diag.update(applied=True, reason="user_authorized_experience",
                before={"over": before, "under": 1-before},
                after={"over": after, "under": 1-after},
                delta_pp={"over": (after-before)*100, "under": (before-after)*100},
                strategy="同联赛经验已小幅接入；比分与大小球同步复算，按真实赛前赛果继续核验")
    diag["matrix_source"] = "upstream_joint"
    totals["totals_experience"] = diag
    return scores, totals, diag
