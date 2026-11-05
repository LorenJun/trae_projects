"""Immutable paired-price overlay, independent of frozen selected model recipes."""
import json

from domain import paired_odds as paired
from storage.input_objects import store_input_object, load_input_object
from storage.revisions import RevisionRepository, digest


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
    p = dict(zip(paired.KEYS, probabilities))
    after, diagnostic = paired.candidate(p, inputs["snapshot"], calculated["target"]["league"],
                                        calculated["target"]["date"], inputs["as_of"], history)
    bindings = {key: result.get(key) for key in (
        "candidate_receipt", "candidate_score_receipt", "candidate_totals_receipt",
        "candidate_clean_shot_receipt")}
    with repository.transaction() as connection:
        frozen = store_input_object(repository, json.dumps(history, ensure_ascii=False, allow_nan=False),
                                    connection=connection)
        body = {"schema": paired.SCHEMA, "bindings": bindings, "as_of": inputs["as_of"],
                "history_object": frozen, "before": p, "after": after, "diagnostic": diagnostic}
        row = repository.append_in_transaction(
            connection, "paired_odds_inference_receipt", direction["entity"], body,
            idempotency_key=digest(body))
    result.update(candidate_paired_odds_receipt=trial.score.reference(row),
                  paired_odds_adjustment=diagnostic)
    return result


def replay(base_dir, refs, probabilities, inputs, target, score_package, projected, ou):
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
    history = json.loads(load_input_object(repository, body["history_object"]))
    before = dict(zip(paired.KEYS, probabilities))
    after, diagnostic = paired.candidate(before, inputs["snapshot"], target["league"], target["date"],
                                        inputs["as_of"], history)
    if digest([before, after, diagnostic]) != digest([body["before"], body["after"], body["diagnostic"]]):
        raise ValueError("paired_odds_recomputation_conflict")
    p = [after[key] for key in paired.KEYS]
    if diagnostic["applied"]:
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
    return p, projected, ou, diagnostic
