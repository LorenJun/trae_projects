"""Explicitly authorized candidate delivery using immutable, revalidated receipts."""
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from domain import league_market_runtime as market
from domain import league_score_runtime as score
from domain import league_totals_runtime as totals
from domain import league_clean_shot_runtime as clean_shot
from domain.prediction_evidence import BEIJING, parse_time
from storage.revisions import RevisionRepository, digest

SCHEMA = "automatic_league_candidate_delivery_v1"


def enable(base_dir):
    from domain.paired_odds_trial import joint_policy
    clock = datetime.now(BEIJING).isoformat()
    repository = RevisionRepository(base_dir)
    routes = {}
    for league in score.ROUTES:
        direction = market.selected_route(base_dir, league)
        scores = score.selected_route(base_dir, league)
        market.resolve_route(base_dir, direction, league, clock)
        score.resolve_route(base_dir, scores, league, clock)
        total = totals.selected_route(base_dir, league)
        if league in totals.ARMS:
            totals.resolve_route(base_dir, total, league, clock)
        clean_route = clean_shot.selected_route(base_dir, league)
        if clean_route:
            clean_shot.resolve_route(base_dir, clean_route, league, clock)
        body = {"schema": SCHEMA, "league": league, "direction_route": direction,
                "score_route": scores, "totals_route": total, "clean_shot_route": clean_route,
                "effective_at": clock,
                "dependencies": {str(path): score.sha(path) for path in (
                    Path(__file__), Path(__file__).with_name("paired_odds.py"),
                    Path(__file__).with_name("paired_asian.py"),
                    Path(__file__).with_name("paired_two_step.py"),
                    Path(__file__).with_name("totals_experience.py"),
                    Path(__file__).with_name("league_clean_shot_runtime.py"),
                    Path(__file__).with_name("market_water.py"),
                    Path(__file__).with_name("actuarial_calibration.py"),
                    Path(base_dir) / "scripts/research/research_league_totals_water.py",
                    Path(base_dir) / "scripts/research/research_joint_score_totals.py",
                    Path(__file__).with_name("paired_odds_trial.py"))},
                "paired_odds_enabled": True,
                "joint_projection_policy": joint_policy(clock),
                "authorized": True, "production_qualified": False,
                "authorization": "user_2026_11_03_enable_automatic_predictions"}
        routes[league] = score.reference(repository.append(
            "league_trial_delivery_route", league, body, idempotency_key=digest(body)))
    return routes


def receipt(repository, linked, kind):
    row = repository.get_record((linked or {}).get("record_id"))
    if (not row or row["kind"] != kind or row["payload_hash"] != (linked or {}).get("payload_hash")
            or digest(row["payload"]) != row["payload_hash"]):
        raise ValueError("trial_receipt_invalid:" + kind)
    return row


def project(base_dir, result, *, now=None):
    """Client conclusions are ignored; replay frozen inputs without network access."""
    clock = now or datetime.now(BEIJING)
    if clock.tzinfo is None:
        clock = clock.replace(tzinfo=BEIJING)
    refs = result.get("candidate_trial_refs")
    if not refs:
        rows = RevisionRepository(base_dir).history("league_trial_delivery_route", result.get("league_code"))
        if not rows or result.get("candidate_execution_status") != "complete":
            return None
        refs = {"authorization": score.reference(rows[-1]), "direction": result.get("candidate_receipt"),
                "score": result.get("candidate_score_receipt"), "totals": result.get("candidate_totals_receipt"),
                "clean_shot": result.get("candidate_clean_shot_receipt"),
                "paired_odds": result.get("candidate_paired_odds_receipt")}
    repository = RevisionRepository(base_dir)
    auth_row = receipt(repository, refs["authorization"], "league_trial_delivery_route")
    auth = auth_row["payload"]
    league = auth["league"]
    current = repository.history("league_trial_delivery_route", league)[-1]
    if (score.reference(current) != refs["authorization"] or auth["schema"] != SCHEMA
            or auth["authorized"] is not True or auth["production_qualified"] is not False
            or parse_time(auth["effective_at"]) > clock):
        raise ValueError("trial_authorization_invalid_or_superseded")
    for path, expected in auth["dependencies"].items():
        if score.sha(path) != expected:
            raise ValueError("trial_delivery_dependency_changed")
    direction_row = receipt(repository, refs["direction"], "league_market_inference_receipt")
    direction = direction_row["payload"]
    inputs = direction["inputs"]
    if inputs["route"] != auth["direction_route"] or market.selected_route(base_dir, league) != inputs["route"]:
        raise ValueError("trial_direction_route_superseded")
    package = market.resolve_route(base_dir, inputs["route"], league, clock.isoformat())
    calculated = market.calculate(base_dir, package, inputs["identity"], inputs["source"],
                                  inputs["snapshot"], inputs["as_of"])
    if digest(calculated) != digest(direction["calculated"]):
        raise ValueError("trial_direction_recomputation_conflict")
    target = calculated["target"]
    if (target["league"] != league or not parse_time(auth["effective_at"]) <= parse_time(inputs["as_of"]) <= clock
            or clock >= parse_time(target["kickoff"])):
        raise ValueError("trial_expired_or_time_conflict")
    latest = repository.history("league_market_inference_receipt", direction_row["entity"])[-1]
    if score.reference(latest) != refs["direction"]:
        raise ValueError("trial_direction_receipt_superseded")
    score_row = receipt(repository, refs["score"], "league_score_inference_receipt")
    scores = score_row["payload"]
    if (scores["direction_receipt"] != refs["direction"] or scores["route"] != auth["score_route"]
            or score.selected_route(base_dir, league) != scores["route"]
            or score_row["entity"] != direction_row["entity"]
            or not parse_time(inputs["as_of"]) <= parse_time(scores["as_of"]) <= clock):
        raise ValueError("trial_score_binding_conflict")
    score_package = score.resolve_route(base_dir, scores["route"], league, clock.isoformat())
    projected = score.calculate(base_dir, score_package, calculated)
    if digest(projected) != digest(scores["score_projection"]):
        raise ValueError("trial_score_recomputation_conflict")
    ou = None
    if auth["totals_route"]:
        total_row = receipt(repository, refs["totals"], "league_totals_inference_receipt")
        total = total_row["payload"]
        if (total["direction_receipt"] != refs["direction"] or total["route"] != auth["totals_route"]
                or total_row["entity"] != direction_row["entity"]
                or not parse_time(inputs["as_of"]) <= parse_time(total["as_of"]) <= clock):
            raise ValueError("trial_totals_binding_conflict")
        total_package = totals.resolve_route(base_dir, total["route"], league, clock.isoformat())
        ou = totals.calculate(total_package, calculated, inputs["snapshot"])
        if digest(ou) != digest(total["totals_projection"]):
            raise ValueError("trial_totals_recomputation_conflict")
    snapshot = inputs["snapshot"]
    probabilities = calculated["probabilities"]
    active_clean = clean_shot.selected_route(base_dir, league)
    if active_clean != auth.get("clean_shot_route"):
        raise ValueError("trial_clean_shot_route_superseded")
    if active_clean:
        clean_row = receipt(repository, refs.get("clean_shot"), "league_clean_shot_inference_receipt")
        clean = clean_row["payload"]
        if (clean.get("schema") != clean_shot.SCHEMA or clean["route"] != active_clean
                or clean["direction_receipt"] != refs["direction"]
                or clean["score_receipt"] != refs["score"]
                or clean_row["entity"] != direction_row["entity"]
                or not parse_time(scores["as_of"]) <= parse_time(clean["as_of"]) <= clock):
            raise ValueError("trial_clean_shot_binding_conflict")
        latest_clean = repository.history("league_clean_shot_inference_receipt", clean_row["entity"])[-1]
        if score.reference(latest_clean) != refs["clean_shot"]:
            raise ValueError("trial_clean_shot_receipt_superseded")
        clean_package = clean_shot.resolve_route(base_dir, active_clean, league, clock.isoformat())
        joint_projection = clean_shot.calculate(base_dir, clean_package, calculated, inputs, score_package)
        if digest(joint_projection) != digest(clean["joint_projection"]):
            raise ValueError("trial_clean_shot_recomputation_conflict")
        probabilities = joint_projection["probabilities"]
        projected, ou = joint_projection["score_projection"], joint_projection["totals_projection"]
    paired_diag = {"applied": False, "reason": "legacy_delivery_authorization"}
    if auth.get("paired_odds_enabled"):
        from domain.paired_odds_trial import replay
        probabilities, projected, ou, paired_diag = replay(
            base_dir, refs, probabilities, inputs, target, score_package, projected, ou,
            joint_projection_policy=auth.get("joint_projection_policy"))
    p = dict(zip(("home_win", "draw", "away_win"), probabilities))
    # Other leagues retain their selected score model's totals mean without a water adjustment.
    if ou is None:
        if auth.get("joint_projection_policy"):
            raise ValueError("trial_current_joint_totals_missing")
        from domain.actuarial_calibration import totals_distribution, quoted_totals
        line = calculated["features"]["direction_features"][19]
        mean = sum(projected["goal_intensities"].values())
        distribution = totals_distribution(mean, line)
        quote = quoted_totals(snapshot["大小球"], line)
        if not quote["available"]:
            raise ValueError("trial_baseline_totals_quote_missing")
        ou = {"line": line, "total_lambda": mean, "arm": "selected_score_baseline",
              "quote": quote, "distributions": distribution,
              "side": "over" if distribution["over"]["nonpush_stake_share"] > .5 else "under"}
    return {"schema_version": 1, "prediction_blocked": True, "production_qualified": False,
            "blocked_reason": "candidate_live_acceptance_pending", "status": "CANDIDATE_TRIAL",
            "candidate_delivery_status": "complete", "candidate_trial_refs": deepcopy(refs),
            "candidate_execution_status": "complete", "trial_execution": True,
            "league_code": league, "match_id": snapshot["match_id"],
            "home_team": snapshot.get("home_team"), "away_team": snapshot.get("away_team"),
            "match_date": target["date"], "match_time": parse_time(target["kickoff"]).astimezone(BEIJING).strftime("%H:%M"),
            "timestamp": inputs["as_of"], "expires_at": target["kickoff"],
            "final_probabilities": p, "prediction": ("主胜", "平局", "客胜")[max(range(3), key=lambda i: probabilities[i])],
            "candidate_score_projection": projected, "over_under": ou,
            "paired_odds_adjustment": paired_diag,
            "market_snapshot": deepcopy(snapshot),
            "market_review_snapshot": deepcopy(calculated["market_review_snapshot"]),
            "persisted": {"enabled": False, "archived": False, "memory_updated": False}}
