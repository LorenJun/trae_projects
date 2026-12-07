"""Versioned selection integrity, separate from model and publication qualification."""
from copy import deepcopy
import hashlib
import math
from pathlib import Path

from domain.decision_record import canonical_bytes
from domain.selection_policy import build_selection_policy, LABEL_TO_CODE

SCHEMA = "selection_decision_v4"
BOUND_FIELDS = ("league_code", "home_team", "away_team", "match_id", "match_date",
                "match_time", "expires_at", "final_probabilities", "all_probabilities",
                "market_snapshot", "selection_policy", "candidate_trial_refs",
                "prediction_blocked", "production_qualified", "betting_decision",
                "market_avoid", "important_upset_alert", "selection_context",
                "increment_audit", "prematch_context", "new_information_shadow")
PREVIOUS_BOUND_FIELDS = BOUND_FIELDS
BOUND_FIELDS = (*BOUND_FIELDS, "favorite_data_anomaly")


def sha(value):
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def logic_hashes():
    return {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in ("selection_decision.py", "selection_policy.py", "selection_solver.py",
                         "league_increment_audit.py", "prematch_context.py", "lineup_quality.py",
                         "prematch_increment.py", "prematch_information.py")}


def seal(result, *, scope="formal", adapter=None):
    """Integrity seal only; cannot authorize publication or candidate tickets."""
    policy = result.get("selection_policy") or {}
    if not policy.get("available"):
        return result
    body = {"schema": SCHEMA, "scope": scope, "policy": deepcopy(policy),
            "input_sha256": sha({k: result.get(k) for k in BOUND_FIELDS}),
            "snapshot_canonical_sha256": sha(result.get("market_snapshot")),
            "captured_at": (result.get("market_snapshot") or {}).get("captured_at"),
            "model_refs": deepcopy(result.get("candidate_trial_refs")),
            "logic_sha256": logic_hashes(), "adapter": deepcopy(adapter)}
    result["selection_decision"] = {**body, "sha256": sha(body)}
    return result


def verified(result):
    """Accept the recorded logic version, not a silent recomputation with today's code."""
    record = result.get("selection_decision")
    if not isinstance(record, dict):
        return None
    body = {k: v for k, v in record.items() if k != "sha256"}
    legacy = record.get("schema") == "selection_decision_v1"
    old_v2 = record.get("schema") == "selection_decision_v2"
    old_v3 = record.get("schema") == "selection_decision_v3"
    fields = (PREVIOUS_BOUND_FIELDS[:-3] if legacy else PREVIOUS_BOUND_FIELDS[:-1]
              if old_v2 else PREVIOUS_BOUND_FIELDS if old_v3 else BOUND_FIELDS)
    if (record.get("schema") not in (SCHEMA, "selection_decision_v1", "selection_decision_v2", "selection_decision_v3")
            or (legacy and any(k in result for k in PREVIOUS_BOUND_FIELDS[-3:]))
            or (old_v2 and "new_information_shadow" in result)
            or ((legacy or old_v2 or old_v3) and "favorite_data_anomaly" in result)
            or record.get("sha256") != sha(body)
            or record.get("input_sha256") != sha({k: result.get(k) for k in fields})
            or record.get("policy") != result.get("selection_policy")
            or record.get("scope") not in ("formal", "candidate_observation")):
        raise ValueError("selection_decision_integrity_conflict")
    policy = record["policy"]
    codes = policy.get("selection_codes") or []
    if (not codes or any(c not in LABEL_TO_CODE.values() for c in codes)
            or len(set(codes)) != len(codes)
            or not set(policy.get("required_cover_codes") or []).issubset(codes)
            or (policy.get("forbid_single") and len(codes) < 2)):
        raise ValueError("selection_decision_constraints_invalid")
    return deepcopy(record)


def finalize_formal(result):
    """Run once after qualification/risk projection, then downstream consumers copy."""
    if result.get("prediction_blocked") or result.get("production_qualified") is False:
        return result
    policy = deepcopy(result.get("selection_policy")) or build_selection_policy(result)
    if not policy.get("available"):
        return result
    original_codes = list(policy["selection_codes"])
    reverse = {code: label for label, code in LABEL_TO_CODE.items()}
    policy.setdefault("selections", [reverse[c] for c in original_codes])
    policy.setdefault("minimum_selection_count", len(original_codes))
    from domain.selection_solver import SelectionConstraints, solve_selection
    alert = result.get("important_upset_alert") or {}
    required = list(dict.fromkeys([*policy["selection_codes"],
                                   *alert.get("required_cover_codes", [])]))
    if any(code not in LABEL_TO_CODE.values() for code in required):
        raise ValueError("formal_alert_cover_invalid")
    constraints = SelectionConstraints(
        minimum_count=max(policy["minimum_selection_count"], 2 if alert.get("forbid_single") else 1),
        mandatory_labels=tuple(label for label, code in LABEL_TO_CODE.items() if code in required),
        ranking=tuple(dict.fromkeys([*policy["selections"], *LABEL_TO_CODE])))
    solved = solve_selection(constraints)
    if solved["status"] != "complete":
        raise ValueError("formal_selection_constraint_conflict")
    labels = solved["selections"]
    codes = [LABEL_TO_CODE[label] for label in labels]
    policy.update(selections=labels, selection_codes=codes, required_cover_codes=codes,
                  minimum_selection_count=len(codes), selection_solver=solved)
    policy["selection_constraints"] = {
        "minimum_count": constraints.minimum_count, "maximum_count": constraints.maximum_count,
        "mandatory_labels": list(constraints.mandatory_labels), "ranking": list(constraints.ranking),
        "budget_relaxation_allowed": False}
    from domain.selection_policy import build_tail_audit
    current_tail = build_tail_audit(result, labels)
    policy["tail_audit"] = {
        **current_tail, **(policy.get("tail_audit") or {}),
        "remaining_probability": current_tail["remaining_probability"],
        "omitted_probabilities": current_tail["omitted_probabilities"],
        "draw_omitted": current_tail["draw_omitted"],
        "mandatory_labels": list(constraints.mandatory_labels),
        "mandatory_covers_passed": set(constraints.mandatory_labels).issubset(labels)}
    if len(codes) > 1:
        policy.update(single_allowed=False, forbid_single=True)
        if policy["action"] in ("single_allowed", "double_required"):
            policy["action"] = "double_required" if len(codes) == 2 else "triple_required"
        if codes != original_codes or alert.get("forbid_single"):
            policy["advice"] = "保护要求：至少选" + "/".join(codes)
    if alert.get("market_avoid"):
        policy.update(action="avoid", market_avoid=True)
    result["selection_policy"] = policy
    return seal(result)


def public_projection(source, projection):
    """Bind a sanitized view to its verified original without rerunning selection."""
    from domain.public_schema import nested_public_value
    original = verified(source)
    if original["scope"] != "formal":
        raise ValueError("public_selection_requires_formal_source")
    projection["selection_policy"] = nested_public_value(original["policy"], field="selection_policy")
    body = {
        "schema": SCHEMA, "scope": "formal", "policy": deepcopy(projection["selection_policy"]),
        "input_sha256": sha({k: projection.get(k) for k in BOUND_FIELDS}),
        "snapshot_canonical_sha256": sha(projection.get("market_snapshot")),
        "captured_at": (projection.get("market_snapshot") or {}).get("captured_at"),
        "model_refs": deepcopy(projection.get("candidate_trial_refs")),
        "logic_sha256": deepcopy(original["logic_sha256"]),
        "adapter": {"schema": "public_selection_projection_v1",
                    "source_decision_sha256": original["sha256"],
                    "source_input_sha256": original["input_sha256"]},
    }
    projection["selection_decision"] = {**body, "sha256": sha(body)}
    verified(projection)
    return projection


def restore_candidate(base_dir, projection, recorded=None):
    """Receipt verification precedes replay of the exact queued candidate decision."""
    if not recorded or not recorded.get("selection_decision"):
        return candidate(base_dir, projection)
    decision = verified(recorded)
    if (decision["scope"] != "candidate_observation"
            or projection.get("candidate_delivery_status") != "complete"
            or recorded.get("candidate_delivery_status") != "complete"
            or recorded.get("production_qualified") is not False):
        raise ValueError("candidate_selection_replay_invalid")
    # Context and shadow fields are frozen in the queued object; baseline comes from receipts.
    for key, value in projection.items():
        # The adapter augments this review with alignment; its copy is selection-bound.
        if key != "market_review_snapshot" and sha(recorded.get(key)) != sha(value):
            raise ValueError("candidate_selection_replay_conflict:" + key)
    return deepcopy(recorded)


def candidate(base_dir, projection):
    """Called only after league_trial_delivery.project has replayed all receipts."""
    from domain.league_trial_delivery import receipt
    from storage.revisions import RevisionRepository
    from domain.market_quality import assess_full_real_market
    if (projection.get("candidate_delivery_status") != "complete"
            or projection.get("production_qualified") is not False):
        raise ValueError("candidate_selection_requires_verified_projection")
    row = receipt(RevisionRepository(base_dir), projection["candidate_trial_refs"]["direction"],
                  "league_market_inference_receipt")["payload"]
    snapshot = projection["market_snapshot"]
    if sha(snapshot) != sha(row["inputs"]["snapshot"]):
        raise ValueError("candidate_selection_snapshot_conflict")
    gate = assess_full_real_market(snapshot)
    if not gate["passed"]:
        raise ValueError("candidate_selection_three_markets_required")
    context = deepcopy(row["calculated"].get("state") or {})
    review = deepcopy(projection.get("market_review_snapshot") or {})
    euro = {str(r["company"]): r for r in review.get("paired_euro", [])}
    signals = []
    for asian in review.get("paired_ah", []):
        paired = euro.get(str(asian["company"]))
        if not paired:
            continue
        home_move = paired["final"][0] - paired["initial"][0]
        ah_move = asian["home_support_line_change"]
        if not ah_move:
            ah_move = asian.get("same_line_home_price_probability_change")
        if ah_move is not None and abs(home_move) > 1e-12 and abs(ah_move) > 1e-12:
            signals.append({"company": asian["company"], "home_euro_move": home_move,
                            "home_asian_move": ah_move, "divergent": home_move * ah_move < 0})
    divergence = sum(s["divergent"] for s in signals)
    review["alignment"] = ("euro_asian_divergence" if signals and divergence == len(signals)
                           else "euro_asian_partial_divergence" if divergence
                           else "euro_asian_alignment" if signals else "unknown")
    ou = projection["over_under"]
    shares = {side: ou["distributions"][side]["nonpush_stake_share"]
              for side in ("over", "under")}
    if any(not isinstance(v, (int, float)) or not 0 <= v <= 1 for v in shares.values()):
        raise ValueError("candidate_selection_totals_share_invalid")
    if abs(sum(shares.values()) - 1) > 1e-6:
        raise ValueError("candidate_selection_totals_share_sum_invalid")
    from domain.actuarial_calibration import market_totals_mean
    try:
        model_mean = float(ou["total_lambda"])
    except (KeyError, TypeError, ValueError):
        model_mean = None
    if model_mean is not None and (not math.isfinite(model_mean) or model_mean <= 0):
        raise ValueError("candidate_selection_model_mean_invalid")
    market_mean = market_totals_mean(snapshot["大小球"], ou["line"])
    if model_mean is None:
        mean_divergence = {
            "available": False, "triggered": False, "threshold": .75,
            "reason": "model_total_mean_missing",
        }
    elif not market_mean["available"]:
        mean_divergence = {
            "available": False, "triggered": False, "threshold": .75,
            "model_total_lambda": model_mean, "reason": market_mean["reason"],
        }
    else:
        delta = model_mean - market_mean["total_lambda"]
        mean_divergence = {
            "available": True, "triggered": abs(delta) >= .75, "threshold": .75,
            "model_total_lambda": model_mean,
            "market_total_lambda": market_mean["total_lambda"],
            "delta": delta, "absolute_delta": abs(delta),
            "market_quote": market_mean["quote"],
            "probability_basis": market_mean["probability_basis"],
        }
    adapter = {"schema": "candidate_selection_context_v1",
               "totals_semantics": "asian_nonpush_stake_share",
               "rest_scope": "same_league_only", "independent_model_available": False,
               "market_draw_devig": "inverse_odds_proportional",
               "alignment": review["alignment"], "paired_signals": signals,
               "captured_at": snapshot.get("captured_at")}
    # This local view is only for the selector. The delivered object stays blocked.
    view = deepcopy(projection)
    view["prediction_blocked"] = False
    view["market_review_snapshot"] = review
    view["selection_context"] = {"totals": {
                                     "line": ou["line"], **shares,
                                     "market_mean_divergence": mean_divergence,
                                 },
                                 "state": context, "semantics": adapter}
    if mean_divergence["triggered"]:
        view["market_avoid"] = True
        upset = deepcopy(view.get("upset_potential") or {})
        upset["index"] = max(70, float(upset.get("index") or 0))
        view["upset_potential"] = upset
        projection["market_avoid"] = True
        alert = deepcopy(projection.get("important_upset_alert") or {})
        alert.update(market_avoid=True, forbid_single=True,
                     totals_mean_divergence=deepcopy(mean_divergence),
                     totals_mean_warning="模型总进球均值与真实盘口明显背离：剔除大小球单向判断，禁止单选。")
        alert["strategy"] = alert["totals_mean_warning"] + (
            " " + str(alert["strategy"]) if alert.get("strategy") else "")
        alert["reasons"] = [
            f"模型均值{model_mean:.2f}球，真实盘口反解{market_mean['total_lambda']:.2f}球",
            *(alert.get("reasons") or [])]
        projection["important_upset_alert"] = alert
        view["important_upset_alert"] = alert
    from result_manager_common import LEAGUE_NAMES
    view["league_name"] = LEAGUE_NAMES.get(view["league_code"], view["league_code"])
    policy = build_selection_policy(view)
    policy.update(observation_only=True, production_qualified=False,
                  totals_probability_semantics=adapter["totals_semantics"])
    projection.update(selection_policy=policy, selection_context=view["selection_context"],
                      market_review_snapshot=review)
    from domain.league_increment_audit import candidate_audit
    from domain.prematch_context import observe
    projection["increment_audit"] = candidate_audit(base_dir, projection, row)
    mean_divergence["stages"] = []
    for stage in projection["increment_audit"].get("stages") or []:
        scores = stage.get("score_projection") or {}
        totals = stage.get("totals_projection") or {}
        value = totals.get("total_lambda", scores.get("matrix_mean"))
        if value is None and scores.get("goal_intensities"):
            value = sum(scores["goal_intensities"].values())
        if value is not None:
            mean_divergence["stages"].append({"layer": stage["layer"], "total_lambda": value,
                "delta_from_market": value-market_mean["total_lambda"]
                    if market_mean.get("available") else None})
    mean_divergence["first_divergent_layer"] = next(
        (s["layer"] for s in mean_divergence["stages"]
         if s["delta_from_market"] is not None and abs(s["delta_from_market"]) >= .75), None)
    projection["selection_context"]["totals"]["market_mean_divergence"] = deepcopy(mean_divergence)
    target = deepcopy(row["calculated"]["target"])
    target.setdefault("team_id_namespace", "fotmob")
    projection["prematch_context"] = observe(snapshot, target, as_of=row["inputs"]["as_of"])
    from domain.prematch_increment import attach
    attach(base_dir, projection)
    if not (projection.get("new_information_shadow") or {}).get("favorite_data_anomaly"):
        from domain.favorite_anomaly import observe
        projection["favorite_data_anomaly"] = observe(base_dir, projection)
    return seal(projection, scope="candidate_observation", adapter=adapter)
