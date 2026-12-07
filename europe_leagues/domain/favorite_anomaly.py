"""Data diagnostics from frozen joint scores, real quotes and prior-day club form."""
from copy import deepcopy
import math
from statistics import mean, median, pstdev

import numpy as np
from scipy.optimize import brentq
from scipy.special import logsumexp

from domain.market_water import normalize_water_pair
from domain.odds import parse_handicap_value
from domain.prediction_evidence import BEIJING, parse_time
from storage.revisions import RevisionRepository, digest

KEYS = ("home_win", "draw", "away_win")
POLICY = {"schema": "favorite_data_anomaly_v1", "favorite_probability": .60,
          "minimum_price_gap": .05, "minimum_form_drop": .50,
          "conditional_small_win_risk": .40,
          "minimum_reference_matches": 10, "reference_line_distance": .25,
          "reference_win_probability_distance": .10,
          "semantics": "diagnostic_thresholds_not_fitted_causal_effect",
          "production_qualified": False, "formal_probability_shift": 0}


def frozen_matrix(base_dir, refs):
    """Restore current_joint_v2 exactly; never invent a grid from final goal means."""
    from domain import league_trial_delivery as trial
    from domain.paired_odds_trial import continuation_matrix, replay, JOINT_SCHEMA
    from domain.league_clean_shot_runtime import project_matrix
    from scripts.research import research_joint_score_totals as joint
    repository = RevisionRepository(base_dir)
    if not refs.get("paired_odds"):
        return None, {}, {"available": False, "reason": "missing_frozen_joint_receipt"}
    direction_row = trial.receipt(repository, refs["direction"], "league_market_inference_receipt")
    direction = direction_row["payload"]
    calculated, inputs = direction["calculated"], direction["inputs"]
    target = calculated["target"]
    if not parse_time(inputs["snapshot"]["captured_at"]) <= parse_time(inputs["as_of"]) < parse_time(target["kickoff"]):
        raise ValueError("favorite_anomaly_capture_time_conflict")
    from domain.market_quality import assess_full_real_market
    if not assess_full_real_market(inputs["snapshot"])["passed"]:
        raise ValueError("favorite_anomaly_three_markets_required")
    scores = trial.receipt(repository, refs["score"], "league_score_inference_receipt")
    if scores["entity"] != direction_row["entity"] or scores["payload"]["direction_receipt"] != refs["direction"]:
        raise ValueError("favorite_anomaly_score_binding_conflict")
    package = trial.receipt(repository, scores["payload"]["route"], "league_score_model_route")["payload"]
    projected, ou = scores["payload"]["score_projection"], None
    p = calculated["probabilities"]
    if refs.get("totals"):
        row = trial.receipt(repository, refs["totals"], "league_totals_inference_receipt")
        if row["entity"] != direction_row["entity"] or row["payload"]["direction_receipt"] != refs["direction"]:
            raise ValueError("favorite_anomaly_totals_binding_conflict")
        ou = row["payload"]["totals_projection"]
    if refs.get("clean_shot"):
        row = trial.receipt(repository, refs["clean_shot"], "league_clean_shot_inference_receipt")
        if (row["entity"] != direction_row["entity"] or row["payload"]["direction_receipt"] != refs["direction"]
                or row["payload"]["score_receipt"] != refs["score"]):
            raise ValueError("favorite_anomaly_clean_binding_conflict")
        value = row["payload"]["joint_projection"]
        p, projected, ou = value["probabilities"], value["score_projection"], value["totals_projection"]
    paired = trial.receipt(repository, refs["paired_odds"], "paired_odds_inference_receipt")["payload"]
    policy = paired.get("joint_projection_policy") or {}
    if policy.get("schema") != JOINT_SCHEMA:
        return None, direction, {"available": False, "reason": "legacy_joint_grid_not_supported"}
    final_p, final_scores, final_ou, diag = replay(
        base_dir, refs, p, inputs, target, package, projected, ou, joint_projection_policy=policy)
    q = continuation_matrix(p, projected, ou, package, calculated)
    if paired["diagnostic"]["applied"]:
        q = joint.project(q, final_p, float(q @ joint.T))
    totals = diag.get("totals_experience") or {}
    if totals.get("applied"):
        line = final_ou["line"]
        parts = [line-.25, line+.25] if round(line*4) % 2 else [line]
        units = np.mean([np.sign(joint.T-part) for part in parts], axis=0)
        win, loss = np.maximum(units, 0), np.maximum(-units, 0)
        logq = np.log(q)
        def tilted(beta):
            out = np.empty_like(q)
            z = logq+beta*units
            for i in range(3):
                mask = joint.O == i
                out[mask] = np.exp(z[mask]-logsumexp(z[mask]))*final_p[i]
            return out
        desired = totals["after"]["over"]
        def objective(beta):
            r = tilted(beta)
            return float(r @ win)/float(r @ (win+loss))-desired
        q = tilted(brentq(objective, -30, 30, xtol=1e-12))
    check = project_matrix(q, final_p, final_ou["line"], final_ou["quote"], {})
    for key in ("global_top3", "projected_marginals", "goal_intensities"):
        if digest(check["score_projection"][key]) != digest(final_scores[key]):
            # Floating-point projection tolerance, including exact ordering of scores.
            left, right = check["score_projection"][key], final_scores[key]
            if key == "global_top3":
                if [v[0] for v in left] != [v[0] for v in right] or max(
                        abs(a[1]-b[1]) for a, b in zip(left, right)) > 1e-9:
                    raise ValueError("favorite_anomaly_joint_score_conflict")
            elif max(abs(a-b) for a, b in zip(
                    left.values() if isinstance(left, dict) else left,
                    right.values() if isinstance(right, dict) else right)) > 1e-9:
                raise ValueError("favorite_anomaly_joint_marginal_conflict")
    if abs(float(q @ joint.T)-final_ou["total_lambda"]) > 1e-9:
        raise ValueError("favorite_anomaly_joint_totals_conflict")
    return q, direction, {"available": True, "reason": "verified_frozen_current_joint",
                         "probabilities": dict(zip(KEYS, final_p)), "refs": deepcopy(refs),
                         "matrix_hash": digest(q.tolist())}


def quotes(snapshot, *, as_of):
    """Observed same-company prices; qualification is separate from page availability."""
    block = snapshot.get("亚值") or {}
    values, seen = [], {}
    for company in block.get("companies") or []:
        name = company.get("company") or company.get("bookmaker")
        final = company.get("final") or {}
        if not name or any(s in str(name).casefold() for s in ("平均", "average", "consensus")):
            continue
        captured = parse_time(final.get("captured_at") or snapshot.get("captured_at"))
        if not captured or captured > parse_time(as_of):
            raise ValueError("favorite_anomaly_quote_time_conflict")
        line = parse_handicap_value(next((final[k] for k in
            ("handicap_value", "handicap", "handicap_text", "line") if final.get(k) not in (None, "")), None))
        pair = normalize_water_pair(final, ("home_water", "away_water"),
                                    company.get("format") or block.get("format") or block.get("water_format"))
        if line is None or not pair["available"] or not math.isfinite(line) or abs(line*4-round(line*4)) > 1e-8:
            continue
        value = {"company": name, "line": line, "captured_at": captured.isoformat(),
                 "home": pair["home_water_decimal"], "away": pair["away_water_decimal"],
                 "format_source": pair["format_source"],
                 "executable_qualified": final.get("verified") is True}
        if name in seen and seen[name] != value:
            raise ValueError("favorite_anomaly_duplicate_company_conflict")
        if name not in seen:
            values.append(value)
        seen[name] = value
    return sorted(values, key=lambda v: (v["company"] not in ("okooo:27", "Bet365", "B**365"), str(v["company"])))


def distribution(q, quote, side):
    from scripts.research import research_joint_score_totals as joint
    q = np.asarray(q, dtype=float)
    if q.shape != joint.T.shape or not np.isfinite(q).all() or (q < 0).any() or abs(float(q.sum())-1) > 1e-9:
        raise ValueError("favorite_anomaly_joint_probability_invalid")
    line = quote["line"]
    parts = [line-.25, line+.25] if round(line*4) % 2 else [line]
    margin = (joint.H-joint.A).ravel()
    units = np.mean([np.sign((margin+part)*(1 if side == "home" else -1)) for part in parts], axis=0)
    states = {name: float(q[units == value].sum()) for name, value in zip(
        ("win", "half_win", "push", "half_loss", "loss"), (1, .5, 0, -.5, -1))}
    win = float(q @ np.maximum(units, 0))
    loss = float(q @ np.maximum(-units, 0))
    mask = margin > 0 if side == "home" else margin < 0
    win_probability = float(q[mask].sum())
    small_win = float(q[mask & (units < 0)].sum())
    implied = [1/quote["home"], 1/quote["away"]]
    market_share = implied[0 if side == "home" else 1]/sum(implied)
    model_share = win/(win+loss) if win+loss else None
    return {**quote, "side": side, "states": states, "win_probability": win_probability,
            "win_but_lose_handicap_probability": small_win,
            "conditional_win_but_lose_handicap": small_win/win_probability if win_probability else None,
            "model_nonpush_stake_share": model_share, "market_nonpush_stake_share": market_share,
            "price_gap": market_share-model_share if model_share is not None else None,
            "fair_decimal_price": 1+loss/win if win else None,
            "model_quote_net_return": win*(quote[side]-1)-loss,
            "return_is_model_diagnostic": True}


def score_observation(observation, home, away):
    """Score the five AH states and win-but-lose event against the bound actual result."""
    from domain.market_settlement import settle_market
    if not observation.get("available"):
        return None
    q = observation["primary_quote"]
    settled = settle_market(home, away, market="AH", side=q["side"],
                            line=q["line"], decimal_odds=q[q["side"]])
    won = home > away if q["side"] == "home" else away > home
    event = int(won and settled["units"] < 0)
    return {"actual_settlement": settled, "actual_win_but_lose_handicap": event,
            "handicap_brier": sum((p-int(k == settled["label"]))**2 for k, p in q["states"].items()),
            "win_but_lose_brier": (q["win_but_lose_handicap_probability"]-event)**2,
            "signals": {k: observation[k] for k in ("pricing_tension", "form_price_conflict",
                                                   "win_cover_divergence", "joint_signal")},
            "model_net_return_is_diagnostic": True}


def form(state, target):
    """Descriptive within-team change, no claim of significance or return causality."""
    recent = state.get("recent") or []
    day = parse_time(target["kickoff"]).astimezone(BEIJING).date()
    if len(recent) < 5 or len(state.get("previous_ids") or []) < 5:
        return {"available": False, "reason": "insufficient_previous_and_recent_five"}
    for row in recent:
        when = parse_time(row.get("kickoff"))
        if not when or when.astimezone(BEIJING).date() >= day:
            raise ValueError("favorite_anomaly_form_cutoff_conflict")
    ordered = sorted(recent, key=lambda r: parse_time(r["kickoff"]))
    xg = [float(r["xf"]) for r in ordered]
    margins = [r["gf"]-r["ga"] for r in ordered]
    change = state["xgd_change"]
    attack_change = mean(xg[-2:])-mean(xg[:-2])
    return {"available": True, "reason": "frozen_same_league_prior_day_club_form",
            "recent_ids": [r["id"] for r in ordered], "previous_ids": state["previous_ids"],
            "recent_xgd": state["xgd"], "previous_xgd": state["xgd"]-change,
            "xgd_change": change, "recent_mean_goal_margin": mean(margins),
            "latest_two_xgf": mean(xg[-2:]), "earlier_three_xgf": mean(xg[:-2]),
            "attack_change": attack_change,
            "attack_change_in_recent_sd": attack_change/pstdev(xg) if pstdev(xg) > 0 else None,
            "deterioration": change <= -POLICY["minimum_form_drop"] or attack_change <= -POLICY["minimum_form_drop"],
            "opponent_strength_controlled": False, "national_causality_verified": False}


def references(records, target, clock, current):
    """Frozen same-league prior-day peers; same-day examples can never train the alarm."""
    values, ids, seen = [], [], set()
    day = parse_time(target["kickoff"]).astimezone(BEIJING).date()
    for record in records:
        b = record["payload"]
        t = b.get("target") or {}
        a = b.get("favorite_data_anomaly") or {}
        best = a.get("primary_quote") or {}
        when = parse_time(record.get("recorded_at"))
        kickoff = parse_time(t.get("kickoff"))
        if (not when or when > parse_time(clock) or not kickoff
                or kickoff.astimezone(BEIJING).date() >= day or t.get("league") != target["league"]
                or not a.get("available") or a.get("policy") != POLICY or t.get("id") in seen):
            continue
        if (abs(abs(best["line"])-abs(current["line"])) <= POLICY["reference_line_distance"]
                and abs(best["win_probability"]-current["win_probability"]) <= POLICY["reference_win_probability_distance"]):
            seen.add(t["id"])
            values.append(best["conditional_win_but_lose_handicap"])
            ids.append(record["record_id"])
    available = len(values) >= POLICY["minimum_reference_matches"]
    center = median(values) if values else None
    return {"available": available, "n": len(values), "record_ids": ids,
            "median_conditional_small_win": center,
            "current_minus_median": current["conditional_win_but_lose_handicap"]-center if available else None,
            "reason": "matched_prior_day_frozen_peers" if available else "insufficient_matched_prior_day_peers"}


def observe(base_dir, projection, *, records=()):
    q, direction, receipt = frozen_matrix(base_dir, projection["candidate_trial_refs"])
    result = {"policy": POLICY, "available": False, "reason": receipt["reason"],
              "production_qualified": False, "formal_probabilities_changed": False}
    if q is None:
        return result
    p = receipt["probabilities"]
    if any(abs(p[k]-projection["final_probabilities"][k]) > 1e-9 for k in KEYS):
        raise ValueError("favorite_anomaly_probability_binding_conflict")
    top = max(KEYS, key=p.get)
    if top == "draw":
        return {**result, "reason": "draw_is_primary_direction"}
    side = "home" if top == "home_win" else "away"
    target = direction["calculated"]["target"]
    inputs = direction["inputs"]
    if digest(inputs["snapshot"]) != digest(projection["market_snapshot"]):
        raise ValueError("favorite_anomaly_snapshot_binding_conflict")
    panel = [distribution(q, v, side) for v in quotes(inputs["snapshot"], as_of=inputs["as_of"])
             if (v["line"] < 0 if side == "home" else v["line"] > 0)]
    if not panel:
        return {**result, "reason": "no_actual_favorite_giving_handicap_quote"}
    team_form = form(direction["calculated"]["state"][side], target)
    context = references(records, target, inputs["as_of"], panel[0])
    return summarize(result, panel, p, top, side, team_form, context, receipt,
                     base_dir=base_dir, league=target["league"],
                     as_of=inputs["as_of"], match_date=target["date"])


def summarize(result, panel, p, top, side, team_form, context, receipt, *,
              base_dir, league, as_of, match_date):
    """Shared diagnostic rules; AH losses never substitute for a WDL upset."""
    from domain.favorite_knowledge import context as knowledge_context
    primary = panel[0]
    strong = p[top] >= POLICY["favorite_probability"]
    tension = strong and primary["price_gap"] >= POLICY["minimum_price_gap"]
    deterioration = team_form.get("deterioration") is True
    cover_risk = strong and primary["conditional_win_but_lose_handicap"] >= POLICY["conditional_small_win_risk"]
    # A price discrepancy or a descriptive form drop is evidence, not a causal verdict.
    return {**result, "available": True, "reason": "frozen_joint_quote_form_diagnostics",
            "matrix_receipt": receipt, "favorite_side": side, "primary_quote": primary,
            "company_quotes": panel, "club_form": team_form, "historical_context": context,
            "strong_favorite": strong, "pricing_tension": tension,
            "win_cover_divergence": cover_risk,
            "form_price_conflict": strong and deterioration,
            "joint_signal": tension and deterioration,
            "knowledge_context": knowledge_context(base_dir, league=league,
                                                   as_of=as_of, match_date=match_date),
            "national_causality_verified": False,
            "strategy": ("回避热门让球；胜平负同时核对平局/对手保护。"
                         if tension or strong and deterioration else
                         "让球小胜风险偏高，回避深盘；胜平负继续按原概率与保护约束决策。"
                         if cover_risk else
                         "分别按胜平负与让球分布决策，未达到异常阈值。"),
            "important_tip": "数据异常信号尚待前瞻验证；不据此直接扣减胜率或断言国家队疲劳。"}


def lightweight_observation(base_dir, result):
    """Consume the original frozen market-only shape, including mixture tails."""
    from domain.lightweight_score_projection import SCHEMA, SCORE_SCHEMAS, frozen_score_matrix
    from domain.market_quality import assess_full_real_market
    projection = result.get("score_projection") or {}
    unavailable = {"policy": POLICY, "available": False, "production_qualified": False,
                   "formal_probabilities_changed": False}
    if result.get("prediction_blocked") or not assess_full_real_market(
            result.get("market_snapshot") or {})["passed"]:
        return {**unavailable, "reason": "three_markets_required"}
    if projection.get("schema") not in SCORE_SCHEMAS or result.get("score_projection_status") != "complete":
        return {**unavailable, "reason": "market_score_grid_unavailable"}
    p = result["final_probabilities"]
    q = frozen_score_matrix(projection, p)
    top = max(KEYS, key=p.get)
    if top == "draw":
        return {**unavailable, "reason": "draw_is_primary_direction"}
    side = "home" if top == "home_win" else "away"
    clock = result.get("as_of_time") or result.get("run_as_of")
    panel = [distribution(q.ravel(), v, side) for v in
             quotes(result["market_snapshot"], as_of=clock)
             if (v["line"] < 0 if side == "home" else v["line"] > 0)]
    if not panel:
        return {**unavailable, "reason": "no_actual_favorite_giving_handicap_quote"}
    return summarize(unavailable, panel, p, top, side,
        {"available": False, "reason": "market_only_no_verified_club_form"},
        {"available": False, "n": 0, "reason": "market_only_no_frozen_peer_reference"},
        {"available": True, "reason": ("verified_market_only_poisson_shape"
         if projection["schema"] == SCHEMA else "verified_market_only_mixture_shape"),
         "schema": projection["schema"], "matrix_hash": digest(q.ravel().tolist()),
         "independent_model_available": False},
        base_dir=base_dir, league=result["league_code"], as_of=clock,
        match_date=result["match_date"])


def display_lines(result):
    """The same numerical evidence for fourteen-match Markdown, cards and CLI."""
    if result.get("prediction_blocked") and result.get("candidate_delivery_status") != "complete":
        return []
    value = result.get("favorite_data_anomaly") or (
        result.get("new_information_shadow") or {}).get("favorite_data_anomaly") or {}
    if not value:
        return []
    if not value.get("available"):
        return ["热门数据检测：不可用（" + str(value.get("reason")) + "）"]
    q = value["primary_quote"]
    lines = [
        f"热门数据检测：{q['company']} @{q['line']:g} · 赢球 {q['win_probability']:.1%}",
        "让球分布：" + " / ".join(f"{label} {q['states'][key]:.1%}" for key, label in
            (("win", "全赢"), ("half_win", "半赢"), ("push", "走盘"),
             ("half_loss", "半输"), ("loss", "全输"))),
        f"赢球仍输盘 {q['win_but_lose_handicap_probability']:.1%}"
        f"（赢球条件下 {q['conditional_win_but_lose_handicap']:.1%}）",
        f"让球定价差 {q['price_gap']*100:+.1f}个百分点",
        value["strategy"], value["important_tip"]]
    if not value["club_form"].get("available"):
        lines.append("球队状态证据：未知；轻量盘口分布未获独立模型验证。")
    knowledge = value.get("knowledge_context") or {}
    lines.append(f"爆冷知识库：规则 {len(knowledge.get('rule_references') or [])} 条 / "
                 f"本联赛可用观察 {len(knowledge.get('case_references') or [])} 条；仅诊断参考。")
    return lines
