"""League-specific lean draw profiles and prior-day qualification of joint models."""

from datetime import date
import math

from domain.adjustment_ledger import AdjustmentLedger
from domain.draw_classifier import fit, predict, outcome_probabilities
from domain.draw_research import logit, sigmoid, vector
from domain.prediction_evidence import metrics
from domain.draw_validation_state import restore
from domain.draw_history import ADAPTIVE_PACE_LEAGUES, ADAPTIVE_PACE_VERSION

VERSION = "formal_draw_joint_v2"
COMMON = ("market_draw_logit", "market_gap", "total_line", "handicap_depth",
          "paired_draw_change", "favorite_water_change")
PROFILES = {
    "premier_league": (*COMMON, "goal_total", "goal_gap", "recent_draw_rate",
                       "xg_total", "xg_gap", "finishing_gap"),
    "la_liga": (*COMMON, "low_balanced", "goal_total", "goal_gap",
               "xg_total", "xg_gap"),
    "serie_a": (*COMMON, "goal_gap", "recent_draw_rate", "rest_gap",
                "xg_gap", "xg_total"),
    "bundesliga": (*COMMON, "goal_total", "goal_gap", "goal_pace_change",
                   "xg_total", "xg_gap", "xg_pace_change"),
    "ligue_1": (*COMMON, "goal_total", "goal_pace_change", "recent_draw_rate",
               "xg_total", "xg_gap", "xg_pace_change"),
}
NAMES = ("home_win", "draw", "away_win")
EARLY_TRAINING_VERSION = "league_early_season_draw_v1"
RANK_PROFILES = {
    "premier_league": ("market_gap", "total_line", "goal_gap", "xg_gap", "recent_draw_rate"),
    "la_liga": ("low_balanced", "favorite_water_change", "paired_draw_change", "goal_gap", "xg_gap"),
    "serie_a": ("market_gap", "total_line", "goal_gap", "xg_gap", "rest_gap"),
    "bundesliga": ("market_gap", "goal_total", "goal_pace_adaptive", "xg_gap", "xg_pace_adaptive"),
    "ligue_1": ("total_line", "goal_pace_adaptive", "recent_draw_rate", "xg_gap", "xg_pace_adaptive"),
}


def version_for_league(league):
    return "formal_draw_joint_early_pace_v3" if league in ADAPTIVE_PACE_LEAGUES else VERSION


def history_ready(league, audit):
    if not audit or not all(audit.get("availability", {}).values()) \
            or not all(audit.get("availability", {}).get(k) for k in ("goal", "xg")):
        return False
    if league not in ADAPTIVE_PACE_LEAGUES:
        return True
    pace = audit.get("adaptive_pace") or {}
    return pace.get("version") == ADAPTIVE_PACE_VERSION and pace.get("available") is True


def ranked_candidate(rows, *, league, cutoff, values, baseline):
    """Fixed market-logit offset with five league-specific residual signals."""
    artifact = fit(rows, league=league, cutoff=cutoff, arm="league_draw_residual",
                   feature_keys=RANK_PROFILES[league], market_offset=True)
    if artifact is None:
        return None, {"available": False, "reason": "insufficient_league_training"}
    q = predict(values, artifact, league=league, cutoff=cutoff)
    p = outcome_probabilities(q, baseline)
    return p, {"available": True, "artifact": artifact, "draw_probability": q,
               "probabilities": dict(zip(NAMES, p)), "market_logit_coefficient": 1.,
               "feature_profile": list(RANK_PROFILES[league]),
               "feature_availability": {k: values.get(k) is not None
                                        for k in RANK_PROFILES[league]},
               "numeric_signal_count": sum(values.get(k) is not None
                                           for k in RANK_PROFILES[league])}


def early_training_candidate(rows, *, league, cutoff, values, baseline):
    """Monitor a single shrunk market-offset intercept before full-fit eligibility."""
    boundary = date.fromisoformat(cutoff)
    unavailable = {"available": False, "reason": "insufficient_early_league_training"}
    if league not in ADAPTIVE_PACE_LEAGUES:
        return None, {**unavailable, "reason": "early_training_league_not_enabled"}
    train = sorted((r for r in rows if r["league"] == league
                    and date.fromisoformat(r["date"]) < boundary),
                   key=lambda r: (r["date"], r["id"]))
    n = len(train)
    draws = sum(r["y"] == 1 for r in train)
    if n >= 30 and min(draws, n - draws) >= 5:
        return None, {**unavailable, "reason": "mature_league_training"}
    if n < 8 or min(draws, n - draws) < 2:
        return None, {**unavailable, "training_n": n, "training_draws": draws}
    offsets = [logit(vector(r["market"])[1]) for r in train]
    offset = float(values["market_draw_logit"])
    if not math.isfinite(offset):
        raise ValueError("invalid_market_logit_offset")
    # A neutral prior of 30 effective observations shrinks the intercept to zero,
    # preserving real market probabilities rather than importing another league.
    prior_n = 30.
    lo, hi = -30., 30.
    for _ in range(80):
        beta = (lo + hi) / 2
        score = sum(sigmoid(v + beta) for v in offsets) - draws \
            + prior_n * (sigmoid(beta) - .5)
        if score > 0:
            hi = beta
        else:
            lo = beta
    beta = (lo + hi) / 2
    q = sigmoid(offset + beta)
    p = outcome_probabilities(q, baseline)
    artifact = {"version": EARLY_TRAINING_VERSION, "league": league,
                "cutoff_exclusive": cutoff, "training_max_date": train[-1]["date"],
                "training_n": n, "training_draws": draws, "beta": [beta],
                "features": ["market_draw_logit"], "market_logit_coefficient": 1.,
                "market_offset": True, "neutral_prior_n": prior_n,
                "class_weighting": False, "monitor_only": True}
    return p, {"available": True, "reason": "early_season_training_monitor_only",
               "training_stage": "early_market_intercept",
               "draw_probability": q, "probabilities": dict(zip(NAMES, p)),
               "artifact": artifact, "features": values,
               "training_cutoff_exclusive": cutoff,
               "training_max_date": artifact["training_max_date"],
               "training_n": n, "training_draws": draws,
               "sample_confidence": n / (n + prior_n),
               "feature_profile": ["market_draw_logit"],
               "adjustment_eligible": False, "allow_flip": False,
               "selected_model": "existing_final_probabilities",
               "joint_qualification": {"passed": False, "deployment_authorized": False,
                                       "reason": "early_training_monitor_only"},
               "advice": "早期样本仅校准真实盘口平局概率；按最终概率控制风险。",
               "important_note": "低参数早期模型仅监测；真实攻防/xG缺失仍保留，不能据此调权或改判。"}


def projected(baseline, proposed, diag, *, validation_row=None, evidence_mode="certified"):
    ledger, state = (restore(validation_row, evidence_mode=evidence_mode)
                     if validation_row is not None else
                     (AdjustmentLedger(dict(zip(NAMES, baseline))), {}))
    if proposed is not None and diag.get("adjustment_eligible") \
            and not state.get("experience_gate_locked", False):
        ledger.apply(stage="draw_market_model", candidate=dict(zip(NAMES, proposed)),
                     source_group="draw_market_model", independent=False,
                     allow_flip=diag["allow_flip"] and state.get("flip_permission", True) is not False,
                     allowed_flip_target="draw")
    return [ledger.current[k] for k in NAMES]


def qualification(evaluated):
    """A fixed joint gate; results must already be out of fold before the query day."""
    scored = {arm: metrics([(r[arm], r["y"]) for r in evaluated])
              for arm in ("reference", "market", "joint")}
    rescued = damaged = 0
    for row in evaluated:
        before = max(range(3), key=row["reference"].__getitem__)
        after = max(range(3), key=row["joint"].__getitem__)
        rescued += before != row["y"] and after == row["y"]
        damaged += before == row["y"] and after != row["y"]
    enough = len(evaluated) >= 20 and sum(r["y"] == 1 for r in evaluated) >= 5
    # Proper probability scores, rather than recall alone, control deployment.
    good_scores = bool(evaluated) and all(
        scored["joint"][key] <= scored[arm][key] + 1e-12
        for arm in ("reference", "market") for key in ("nll", "brier"))
    passed = enough and rescued >= 2 and damaged == 0 and good_scores
    return {"passed": passed, "reason": "prior_oof_joint_gate_passed" if passed
            else "prior_oof_joint_gate_not_passed", "n": len(evaluated),
            "rescued": rescued, "damaged": damaged, "scores": scored,
            "max_date": max((r["date"] for r in evaluated), default=None),
            "requirements": "n>=20,draws>=5,rescued>=2,damaged=0,NLL/Brier<=reference+market"}


def prior_validation(rows, *, league, cutoff, evidence_mode="certified"):
    from domain.draw_market_model import candidate
    cohort = [r for r in rows if r["league"] == league and r["date"] < cutoff]
    evaluated, excluded = [], {}
    for day in sorted({r["date"] for r in cohort}):
        artifact = fit(cohort, league=league, cutoff=day, arm="league_draw_residual",
                       feature_keys=RANK_PROFILES[league], market_offset=True)
        if artifact is None:
            continue
        for row in (r for r in cohort if r["date"] == day):
            try:
                restore(row, evidence_mode=evidence_mode)
            except (ValueError, KeyError, TypeError, OverflowError) as exc:
                reason = str(exc)
                excluded[reason] = excluded.get(reason, 0) + 1
                continue
            if not history_ready(league, row.get("history_audit")):
                continue
            old, old_diag = candidate(cohort, league=league, cutoff=day,
                                      values=row["features"], baseline=row["baseline"])
            q = predict(row["features"], artifact, league=league, cutoff=day)
            proposed = outcome_probabilities(q, row["baseline"])
            diag = {**old_diag, "allow_flip": old_diag["adjustment_eligible"]
                    and max(range(3), key=proposed.__getitem__) == 1}
            reference = (projected(row["baseline"], old, old_diag, validation_row=row,
                                   evidence_mode=evidence_mode)
                         if league == "la_liga" else row["baseline"])
            evaluated.append({**row, "reference": reference,
                              "joint": projected(row["baseline"], proposed, diag,
                                                 validation_row=row, evidence_mode=evidence_mode),
                              "raw_joint": proposed})
    gate = qualification(evaluated)
    gate.update(evidence_mode=evidence_mode, excluded_states=excluded,
                deployment_authorized=gate["passed"] and evidence_mode == "certified")
    return gate, evaluated
