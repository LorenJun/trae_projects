"""Immutable paired-price overlay, independent of frozen selected model recipes."""
import json

from domain import paired_odds as paired
from domain.prediction_evidence import parse_time
from storage.input_objects import store_input_object, load_input_object
from storage.revisions import RevisionRepository, digest


JOINT_SCHEMA = "current_joint_score_totals_v2"


def joint_policy(effective_at):
    return {"schema": JOINT_SCHEMA, "effective_at": effective_at,
            "production_qualified": False}


def continuation_matrix(probabilities, projected, ou, score_package, calculated):
    """Reconstruct the verified upstream distribution from its original inputs."""
    from scripts.research import research_joint_score_totals as joint
    mean = ou["total_lambda"] if ou else sum(projected["goal_intensities"].values())
    q = joint.base_matrix(score_package["model"],
                          calculated["features"]["direction_features"],
                          calculated["probabilities"])
    return joint.project(q, probabilities, mean)


def continuation_projection(q, probabilities, score_package, calculated, snapshot, ou, evidence):
    from domain.league_clean_shot_runtime import project_matrix
    from domain.actuarial_calibration import quoted_totals
    line = ou["line"] if ou else calculated["features"]["direction_features"][19]
    quote = ou["quote"] if ou else quoted_totals(snapshot["大小球"], line)
    if not quote.get("available"):
        raise ValueError("current_joint_totals_quote_missing")
    value = project_matrix(q, probabilities, line, quote, evidence)
    scores, totals = value["score_projection"], value["totals_projection"]
    scores["method"] = JOINT_SCHEMA
    scores["recipe"] = score_package["model"]["recipe"] + "_current_joint"
    totals["arm"] = JOINT_SCHEMA
    return scores, totals


def attach(base_dir, result):
    if result.get("candidate_execution_status") != "complete":
        return result
    from domain import league_trial_delivery as trial
    repository = RevisionRepository(base_dir)
    direction = trial.receipt(repository, result["candidate_receipt"], "league_market_inference_receipt")
    payload = direction["payload"]
    inputs, calculated = payload["inputs"], payload["calculated"]
    probabilities = calculated["probabilities"]
    if result.get("candidate_clean_shot_receipt"):
        clean = trial.receipt(repository, result["candidate_clean_shot_receipt"],
                              "league_clean_shot_inference_receipt")["payload"]
        probabilities = clean["joint_projection"]["probabilities"]
    history = paired.load(base_dir)
    from domain.paired_two_step import policy
    experience_policy = policy()
    from domain.totals_experience import policy as totals_policy
    totals_experience_policy = totals_policy()
    p = dict(zip(paired.KEYS, probabilities))
    after, diagnostic = paired.live_candidate(p, inputs["snapshot"], calculated["target"]["league"],
                                             calculated["target"]["date"], inputs["as_of"], history,
                                             experience_policy=experience_policy)
    bindings = {key: result.get(key) for key in (
        "candidate_receipt", "candidate_score_receipt", "candidate_totals_receipt",
        "candidate_clean_shot_receipt")}
    with repository.transaction() as connection:
        frozen = store_input_object(repository, json.dumps(history, ensure_ascii=False, allow_nan=False),
                                    connection=connection)
        body = {"schema": paired.SCHEMA, "bindings": bindings, "as_of": inputs["as_of"],
                "history_object": frozen, "before": p, "after": after, "diagnostic": diagnostic}
        if "two_step_experience" in diagnostic:
            body["two_step_policy"] = experience_policy
        authorizations = repository.history("league_trial_delivery_route", calculated["target"]["league"])
        if authorizations and authorizations[-1]["payload"].get("joint_projection_policy"):
            body["joint_projection_policy"] = authorizations[-1]["payload"]["joint_projection_policy"]
            if body["joint_projection_policy"].get("schema") == JOINT_SCHEMA:
                body["totals_experience_policy"] = totals_experience_policy
        row = repository.append_in_transaction(
            connection, "paired_odds_inference_receipt", direction["entity"], body,
            idempotency_key=digest(body))
    result.update(candidate_paired_odds_receipt=trial.score.reference(row),
                  paired_odds_adjustment=diagnostic)
    return result


def replay(base_dir, refs, probabilities, inputs, target, score_package, projected, ou,
           *, joint_projection_policy=None):
    from domain import league_trial_delivery as trial
    repository = RevisionRepository(base_dir)
    row = trial.receipt(repository, refs.get("paired_odds"), "paired_odds_inference_receipt")
    body = row["payload"]
    expected = dict(zip(("candidate_receipt", "candidate_score_receipt", "candidate_totals_receipt",
                         "candidate_clean_shot_receipt"),
                        (refs.get("direction"), refs.get("score"), refs.get("totals"), refs.get("clean_shot"))))
    direction = trial.receipt(repository, refs["direction"], "league_market_inference_receipt")
    if (body["bindings"] != expected or body["schema"] != paired.SCHEMA
            or body["as_of"] != inputs["as_of"] or row["entity"] != direction["entity"]):
        raise ValueError("paired_odds_receipt_binding_conflict")
    frozen_joint = body.get("joint_projection_policy")
    if frozen_joint != joint_projection_policy:
        raise ValueError("joint_projection_policy_binding_conflict")
    if frozen_joint and (frozen_joint != joint_policy(frozen_joint.get("effective_at"))
                         or parse_time(inputs["as_of"]) < parse_time(frozen_joint["effective_at"])):
        raise ValueError("joint_projection_policy_time_or_schema_conflict")
    history = json.loads(load_input_object(repository, body["history_object"]))
    before = dict(zip(paired.KEYS, probabilities))
    if body.get("two_step_policy"):
        after, diagnostic = paired.live_candidate(
            before, inputs["snapshot"], target["league"], target["date"], inputs["as_of"], history,
            experience_policy=body["two_step_policy"])
    else:
        after, diagnostic = paired.candidate(before, inputs["snapshot"], target["league"], target["date"],
                                            inputs["as_of"], history)
    if digest([before, after, diagnostic]) != digest([body["before"], body["after"], body["diagnostic"]]):
        raise ValueError("paired_odds_recomputation_conflict")
    p = [after[key] for key in paired.KEYS]
    current_joint = frozen_joint and frozen_joint["schema"] == JOINT_SCHEMA
    matrix_prior = None
    if current_joint:
        from scripts.research import research_joint_score_totals as joint
        calculated = direction["payload"]["calculated"]
        matrix_prior = continuation_matrix(probabilities, projected, ou, score_package, calculated)
        if diagnostic["applied"]:
            matrix_prior = joint.project(matrix_prior, p, float(matrix_prior @ joint.T))
        projected, ou = continuation_projection(
            matrix_prior, p, score_package, calculated, inputs["snapshot"], ou,
            {"joint_policy": JOINT_SCHEMA, "paired_odds": diagnostic})
    elif diagnostic["applied"]:
        from scripts.research import research_joint_score_totals as joint
        from domain import league_clean_shot_runtime as clean
        from domain.actuarial_calibration import quoted_totals
        q = joint.base_matrix(score_package["model"], direction["payload"]["calculated"]
                              ["features"]["direction_features"], probabilities)
        if ou is None:
            mean = sum(projected["goal_intensities"].values())
            line = direction["payload"]["calculated"]["features"]["direction_features"][19]
            quote = quoted_totals(inputs["snapshot"]["大小球"], line)
        else:
            mean, line, quote = ou["total_lambda"], ou["line"], ou["quote"]
        if not quote.get("available"):
            raise ValueError("paired_odds_totals_quote_missing")
        matrix = joint.project(q, p, mean)
        value = clean.project_matrix(matrix, p, line, quote, {"paired_odds": diagnostic})
        projected, ou = value["score_projection"], value["totals_projection"]
        projected["method"] = "paired_odds_joint_projection_v1"
        projected["recipe"] = score_package["model"]["recipe"] + "_paired_overlay"
        ou["arm"] = "paired_odds_joint_projection"
    if frozen_joint:
        diagnostic = {**diagnostic, "joint_projection_policy": frozen_joint}
    if body.get("totals_experience_policy"):
        if not current_joint:
            raise ValueError("totals_experience_current_joint_policy_required")
        from domain.totals_experience import adjust
        projected, ou, totals_diag = adjust(
            projected, ou, p, inputs["snapshot"], target, inputs["as_of"],
            score_package,
            experience_policy=body["totals_experience_policy"], matrix_prior=matrix_prior)
        diagnostic = {**diagnostic, "totals_experience": totals_diag}
    return p, projected, ou, diagnostic
