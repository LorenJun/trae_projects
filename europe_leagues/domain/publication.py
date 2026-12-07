"""所有入口共享的发布终审和公共结果投影；内部审计不属于公开响应。"""
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from domain.market_quality import block_prediction, enforce_full_real_market_gate
from domain.prediction_evidence import BEIJING, persistence_time_gate
from domain.public_schema import nested_public_value


def _pilot_diagnostics(source, output):
    """Observation diagnostics only; never expose raw bytes or blocked probabilities."""
    market = source.get("prematch_pilot_market")
    if isinstance(market, dict):
        output["prematch_pilot_market"] = {
            "status": str(market.get("status") or "unknown"),
            "attempts": {k: int(v) for k, v in (market.get("attempts") or {}).items()
                         if k in ("欧赔", "亚值", "大小球") and isinstance(v, int)},
            "production_qualified": False}
        if isinstance(market.get("budget_id"), str):
            output["prematch_pilot_market"]["budget_id"] = market["budget_id"]
    risk = source.get("prematch_pilot_risk")
    if isinstance(risk, dict):
        output["prematch_pilot_risk"] = {
            k: str(risk[k]) for k in ("status", "workload", "reason", "error", "callups", "travel",
                                      "arrival", "rotation_motivation") if k in risk}
        output["prematch_pilot_risk"]["production_qualified"] = False
        duty = risk.get("risk") or {}
        # Blocked public responses carry no risk advice derived from model probabilities.
        if duty and not output.get("prediction_blocked"):
            output["prematch_pilot_risk"]["risk"] = {
                k: duty[k] for k in ("important_tip", "asian_advice", "forbid_single")
                if k in duty and isinstance(duty[k], (str, bool))}
    return output


def _decision_payload(result):
    # 推理和风险正文密封；持久化回执、展示persona和门复检不改推理。
    fields = (
        "run_id", "snapshot_id", "run_as_of", "match_date", "match_time", "league_code",
        "fixture_id", "fixture_revision", "fixture_identity_gate", "feature_snapshot",
        "inference_consumption", "inference_consumption_gate", "native_strength_consumption_gate",
        "q_final", "joint_audit", "market_values",
        "probability_top_scores", "risk_candidates",
        "home_team", "away_team", "market_snapshot", "market_chain_policy",
        "final_probabilities", "all_probabilities", "top_scores", "predicted_scores",
        "score_probability_semantics", "score_projection", "score_projection_status", "score_protection",
        "prediction", "predicted_winner", "confidence", "over_under", "total_goals",
        "betting_decision", "selection_policy", "important_upset_alert", "model_manifest",
        "expires_at", "deadline", "staking", "simulation", "reliability", "mode",
        "v2_governance", "input_snapshot_gate", "forecast_argmax", "analysis_direction",
    )
    return {**{key: result.get(key) for key in fields},
            **({"review_learning": result["review_learning"]}
               if "review_learning" in result else {}),
            **({"favorite_data_anomaly": result["favorite_data_anomaly"]}
               if "favorite_data_anomaly" in result else {})}


@dataclass(frozen=True)
class RiskDecision:
    status: str
    reason: str
    checked_at: str
    schema_version: int = 1


def _validate_for_publication(result, *, require_identity=True, now=None):
    """persist 不是门开关；任何硬失败优先于风险策略。"""
    clock = now or datetime.now(BEIJING)
    clock = clock.replace(tzinfo=BEIJING) if clock.tzinfo is None else clock
    if result.get("mode") == "CANDIDATE_FROZEN":
        block_prediction(result, "candidate_internal_only")
    from storage.revisions import digest
    seal = result.get("_risk_seal")
    if seal and seal != digest(_decision_payload(result)) and not result.get("prediction_blocked"):
        block_prediction(result, "sealed_decision_modified")
    if not result.get("prediction_blocked"):
        enforce_full_real_market_gate(result)
    if result.get("feature_snapshot") and result["feature_snapshot"].get("passed") is not True:
        block_prediction(result, "feature_missing_branch_unqualified")
    if result.get("inference_consumption") or result.get("inference_consumption_gate"):
        from domain.inference_consumption import resolve_inference_consumption
        from storage.revisions import RevisionRepository
        try:
            resolved = resolve_inference_consumption(
                RevisionRepository(result.get("_artifact_base_dir") or
                                   str(Path(__file__).resolve().parents[1])),
                result.get("inference_consumption") or {},
                run_id=result.get("run_id"), snapshot_id=result.get("snapshot_id"))
            result["inference_consumption_gate"] = {
                "passed": resolved["production_qualified"],
                "observation_complete": resolved["payload"]["observation_complete"],
                "errors": resolved["qualification_errors"],
                "reason": "native_workflow_qualified" if resolved["production_qualified"]
                          else "native_dependencies_and_transform_qualification_required"}
        except (ValueError, TypeError, KeyError, AttributeError, OSError):
            result["inference_consumption_gate"] = {
                "passed": False, "reason": "inference_consumption_reference_unverified"}
        if result["inference_consumption_gate"]["passed"] is not True:
            block_prediction(result, "inference_consumption_unqualified")
    # 不再要求额外目标补证；已发现的串场/状态冲突仍然阻断。
    identity = result.get("fixture_identity_gate") or {}
    if identity.get("reason") == "fixture_mapping_identity_or_status_conflict":
        block_prediction(result, identity["reason"])
    if result.get("q_final"):
        from domain.joint_distribution import derive_joint
        joint = derive_joint(result["q_final"], target_1x2=result.get("final_probabilities"),
                             tail_mass=(result.get("joint_audit") or {}).get("tail_mass"))
        if not joint["passed"]:
            block_prediction(result, "final_joint_distribution_invalid")
    temporal = persistence_time_gate(result, now=clock, require_identity=require_identity)
    result["persistence_time_gate"] = temporal
    if not temporal["passed"] and not result.get("prediction_blocked"):
        block_prediction(result, temporal["reason"])
    from domain.prediction_evidence import parse_time
    deadline = parse_time(result.get("expires_at") or result.get("deadline"))
    if deadline and clock >= deadline and not result.get("prediction_blocked"):
        block_prediction(result, "publication_expired")
    if result.get("revoked") and not result.get("prediction_blocked"):
        block_prediction(result, "prediction_revoked")
    # 资格诊断不因更早的身份/消费门失败而隐藏；诊断本身不解除已有阻断。
    from domain.model_manifest import validate_manifest
    result["manifest_gate"] = validate_manifest(
        result.get("model_manifest"), league=result.get("league_code"),
        as_of=result.get("run_as_of") or clock.isoformat(),
        base_dir=result.get("_artifact_base_dir") or
        str(Path(__file__).resolve().parents[1]))
    if not result.get("prediction_blocked"):
        from domain.market_chain import assess_current_market
        result["market_chain_gate"] = assess_current_market(
            result.get("market_snapshot"), as_of=clock.isoformat(),
            policy=result.get("market_chain_policy"))
        if not result["market_chain_gate"]["passed"]:
            block_prediction(result, "market_chain_unverified")
        elif not result["manifest_gate"]["passed"]:
            block_prediction(result, "model_manifest_unqualified")
    if result.get("prediction_blocked"):
        decision = RiskDecision("BLOCKED", str(result.get("blocked_reason") or "quality_gate_failed"), clock.isoformat())
    else:
        from domain.betting_decision import SCHEMA_VERSION
        risk = result.get("betting_decision")
        if not isinstance(risk, dict) or risk.get("schema_version") != SCHEMA_VERSION or risk.get("action") not in ("bet", "no_bet", "shadow"):
            block_prediction(result, "risk_review_missing_or_invalid")
            decision = RiskDecision("VETO", "risk_review_missing_or_invalid", clock.isoformat())
        else:
            decision = RiskDecision("PASS" if risk["action"] == "bet" else "HOLD",
                                    "risk_review_completed", clock.isoformat())
    result["risk_decision"] = asdict(decision)
    result["publication_gate"] = {
        "schema_version": 1, "passed": decision.status in ("PASS", "HOLD"),
        "status": decision.status, "reason": decision.reason, "checked_at": clock.isoformat(),
    }
    if decision.status in ("PASS", "HOLD"):
        result["_risk_seal"] = digest(_decision_payload(result))
    return result


def validate_for_publication(result, *, require_identity=True, now=None):
    """关键终审 schema/依赖异常也产出明确拒绝，不向调用者伪装通过。"""
    try:
        return _validate_for_publication(result, require_identity=require_identity, now=now)
    except Exception:
        block_prediction(result, "publication_review_invalid")
        clock = now or datetime.now(BEIJING)
        result["risk_decision"] = asdict(RiskDecision("VETO", "publication_review_invalid", clock.isoformat()))
        result["publication_gate"] = {
            "schema_version": 1, "passed": False, "status": "VETO",
            "reason": "publication_review_invalid", "checked_at": clock.isoformat()}
        return result


def public_prediction(result, *, now=None):
    """允许字段投影。阻断时不复制任何模型、策略、概率或原始日志对象。"""
    if result.get("candidate_trial_refs") or result.get("candidate_execution_status") == "complete":
        from domain.league_trial_delivery import project
        try:
            trial = project(result.get("_artifact_base_dir") or str(Path(__file__).resolve().parents[1]),
                            result, now=now)
            if trial is not None:
                from domain.selection_decision import candidate
                return _pilot_diagnostics(result, candidate(
                    result.get("_artifact_base_dir") or str(Path(__file__).resolve().parents[1]), trial))
        except (ValueError, KeyError, TypeError, AttributeError, OSError, ImportError) as exc:
            result = deepcopy(result)
            block_prediction(result, "candidate_delivery_verification_failed:" + str(exc))
    result = deepcopy(result)
    validate_for_publication(result, now=now)
    identity = ("prediction_id", "revision", "run_id", "snapshot_id", "fixture_id",
                "publication_record_id", "publication_semantic_hash",
                "match_id", "home_team", "away_team", "league_code", "league_name",
                "match_date", "match_time", "timestamp", "expires_at", "runtime_league_code", "league_request",
                "trained_model_id", "trained_model_status", "trained_model_name", "trained_model_training_rows",
                "production_qualified")
    out = {key: deepcopy(result[key]) for key in identity
           if key in result and isinstance(result[key], (str, int, float, type(None)))}
    status = (result.get("publication_gate") or {}).get("status")
    blocked = bool(result.get("prediction_blocked")) or status in ("BLOCKED", "VETO")
    out.update(schema_version=1, status=status or ("BLOCKED" if blocked else "HOLD"),
               prediction_blocked=blocked)
    _pilot_diagnostics(result, out)
    for key in ("reference_only", "archive_only"):
        if key in result:
            out[key] = bool(result[key])
    if "persisted" in result:
        stored = result.get("persisted") or {}
        out["persisted"] = {key: bool(stored.get(key)) for key in (
            "enabled", "archived", "memory_updated", "result_sync_registered", "archive_only") if key in stored}
    if blocked:
        out["blocked_reason"] = str(result.get("blocked_reason") or "publication_rejected")
        gate = result.get("market_quality_gate") or {}
        out["missing_markets"] = [str(x) for x in gate.get("missing_markets", [])]
        out["evidence_cutoff"] = result.get("run_as_of")
        out["supplement_status"] = (result.get("market_fetch_failure") or {}).get("status", "execution_blocked")
        if result.get("candidate_execution_error"):
            out["candidate_execution_error"] = str(result["candidate_execution_error"])
        source_failure = result.get("candidate_execution_failure")
        if isinstance(source_failure, dict):
            out["candidate_execution_failure"] = {
                key: deepcopy(source_failure[key]) for key in (
                    "provider", "status", "retryable", "error_type")
                if key in source_failure and isinstance(source_failure[key], (str, bool))}
        out["evidence_gaps"] = list((result.get("market_chain_gate") or {}).get("errors") or [])
        out["qualification_gaps"] = sorted(set(
            str(error) for name in ("manifest_gate", "inference_consumption_gate",
                                   "feature_snapshot")
            for error in ((result.get(name) or {}).get("errors") or [])))
        failure = result.get("market_fetch_failure") or {}
        if isinstance(failure, dict):
            out["market_fetch_failure"] = {key: deepcopy(failure[key]) for key in (
                "status", "retryable", "message", "driver") if key in failure
                and isinstance(failure[key], (str, bool, type(None)))}
        return out
    fields = ("prediction", "predicted_winner", "confidence", "final_probabilities",
              "all_probabilities", "top_scores", "predicted_scores", "over_under",
              "score_probability_semantics", "score_projection", "score_projection_status", "score_protection",
              "total_goals", "important_upset_alert", "betting_decision", "selection_policy", "selection_decision",
              "market_review_snapshot", "risk_decision", "publication_gate", "persisted",
              "reliability", "forecast_argmax", "analysis_direction", "strategy",
              "recommended_market", "recommended_secondary_markets", "market_specialization",
              "market_grade", "market_caution", "market_avoid", "market_note", "storage_mode",
              "internal_match_id", "external_match_id", "teams_match_id", "runtime_profile",
              "reference_only_live_market_notice", "simulation",
              "home_strength", "away_strength", "upset_potential", "historical_odds_reference",
              "euro_upset_similarity", "retrieved_memory_explanation", "live_betting_advice",
              "v2_governance", "probability_top_scores", "risk_candidates",
              "expected_goals", "score_probability_audit", "market_snapshot",
              "draw_market_model", "draw_condition_observation", "q_final", "joint_audit", "market_values",
              "paired_odds_adjustment", "selection_context", "increment_audit",
              "prematch_context", "new_information_shadow", "favorite_data_anomaly", "review_learning")
    if not result.get("paired_odds_adjustment"):
        paired = ((result.get("realtime") or {}).get("context_applied") or {}).get("paired_odds_adjustment")
        if paired:
            result["paired_odds_adjustment"] = paired
    out.update({key: nested_public_value(result[key], field=key) for key in fields if key in result})
    fusion = result.get("model_fusion_analysis") or {}
    out["probability_sources"] = {
        "model": nested_public_value(fusion.get("stage1_model_only")),
        "market": nested_public_value((fusion.get("stage2_market_fusion") or {}).get("market_probs")),
        "combined": nested_public_value(result.get("final_probabilities")),
    }
    out["simulation"] = {"enabled": False, "stake_fraction": 0.0,
                         "reason": "simulation_policy_and_daily_exposure_not_qualified"}
    if result.get("selection_policy"):
        from domain.selection_decision import finalize_formal, public_projection
        # Selection runs after all risk fields; the same result goes to every channel.
        if result.get("selection_decision"):
            out = public_projection(result, out)
        else:
            out["selection_policy"] = nested_public_value(result["selection_policy"], field="selection_policy")
            out = finalize_formal(out)
    return out


def delivery_prediction(result, *, base_dir=None, now=None, channel=None):
    """渲染/投递重读已发布版本；客户端字段不能覆盖账本中的结论。"""
    from pathlib import Path
    from domain.model_manifest import validate_manifest
    root = base_dir or str(Path(__file__).resolve().parents[1])
    publication = result.get("publication_record") or {}
    reference = result.get("publication_record_id") or publication.get("record_id")
    prediction_id = result.get("prediction_id") or result.get("run_id") or publication.get("prediction_id")
    if reference and prediction_id:
        try:
            from domain.publisher import Publisher
            envelope = Publisher(root).envelope(prediction_id, record_id=reference, now=now)
            if envelope is not None:
                if channel and envelope.get("is_current") and not envelope.get("prediction_blocked"):
                    Publisher(root).enqueue(
                        {"published": True, "prediction_id": prediction_id, "record_id": reference},
                        channel=channel, key=reference + ":" + channel)
                return envelope
        except Exception:
            pass
        source = deepcopy(result)
        block_prediction(source, "publication_reference_unavailable")
        return public_prediction(source, now=now)
    source = deepcopy(result)
    source["_artifact_base_dir"] = str(root)
    if not source.get("prediction_blocked") and source.get("model_manifest"):
        gate = validate_manifest(source["model_manifest"], league=source.get("league_code"),
                                 as_of=source.get("run_as_of"), base_dir=root)
        if not gate["passed"]:
            block_prediction(source, "delivery_artifact_integrity_failed")
    return public_prediction(source, now=now)


def public_response(value):
    """批次中的每场也使用相同投影；容器结构不授予内部推理公开权限。"""
    if isinstance(value, dict):
        if (value.get("execution_policy") == "user_authorized_issue_market_trial_v1"
                and value.get("production_qualified") is False
                and value.get("state") == "complete"):
            from domain.fourteen_market_trial import verified_delivery_report
            try:
                return verified_delivery_report(value, base_dir=Path(__file__).resolve().parents[1])
            except (ValueError, KeyError, OSError, TypeError):
                # 无有效整期冻结证据时继续走正式失败关闭投影。
                pass
        if value.get("mode") == "CANDIDATE_FROZEN":
            return {"schema_version": 1, "status": "BLOCKED", "prediction_blocked": True,
                    "blocked_reason": "candidate_internal_only",
                    "fixture_id": value.get("fixture_id"), "stake_fraction": 0}
        if any(key in value for key in ("prediction_blocked", "final_probabilities", "publication_gate",
                                       "predicted_winner", "blocked_shadow_prediction", "model_fusion_analysis")):
            return public_prediction(value)
        return {key: public_response(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [public_response(item) for item in value]
    return value


def complete_risk_review(result, *, base_dir=None, defer_publication=False):
    """关键风险模块异常失败关闭；普通观测故障不进入这个终审分支。"""
    if base_dir is not None:
        result["_artifact_base_dir"] = str(base_dir)
    if result.get("_risk_seal"):
        return validate_for_publication(result)
    if base_dir is not None and result.get("model_manifest"):
        from domain.model_manifest import validate_manifest
        gate = validate_manifest(result["model_manifest"], league=result.get("league_code"),
                                 as_of=result.get("run_as_of"), base_dir=base_dir)
        if not gate["passed"]:
            result["manifest_gate"] = gate
            block_prediction(result, "model_artifact_integrity_failed")
    try:
        from domain.betting_decision import apply_betting_decision
        apply_betting_decision(result, base_dir=base_dir)
    except Exception:
        block_prediction(result, "risk_review_unavailable")
    # 主编排器先计算风险，再保存真实消费收据，最后统一终审。
    # 此选项不授予发布资格，也不撤销已发现的硬失败。
    return result if defer_publication else validate_for_publication(result)
