"""只读运行观测，不公开原文、路径、凭证或异常正文。"""
from collections import Counter, defaultdict
import math

from domain.prediction_evidence import parse_time
from domain.simulation_exposure import exposure_report


def operational_report(repository):
    starts, durations, statuses = {}, defaultdict(list), Counter()
    for record in repository.list_records("dag_event"):
        payload = record["payload"]
        token, clock = payload.get("token"), parse_time(payload.get("at"))
        node = record["entity"].rsplit(":", 1)[-1]
        if not clock or not token:
            continue
        if payload.get("status") == "RUNNING":
            starts[token] = clock
        else:
            statuses[payload.get("status") or "UNKNOWN"] += 1
            if token in starts and clock >= starts[token]:
                durations[node].append((clock - starts[token]).total_seconds())
    timing = {node: {"n": len(values), "p95_seconds": sorted(values)[math.ceil(.95 * len(values)) - 1],
                     "max_seconds": max(values), "basis": "observed_node_wall_time"}
              for node, values in sorted(durations.items())}
    deliveries = Counter(row["payload"].get("status") or "UNKNOWN"
                         for row in repository.list_records("delivery_event"))
    captures = repository.list_records("market_evidence")
    gaps = Counter()
    for record in captures:
        item = ((record["payload"].get("payload") or {}).get("market_chain_capture") or {})
        for error in item.get("errors") or []:
            # 只接受明确的短原因码，永不输出采集正文。
            if isinstance(error, str) and len(error) <= 120 and all(c.isalnum() or c in "_:." for c in error):
                gaps[error] += 1
    sources, features = Counter(), Counter()
    for record in repository.list_records("source_response"):
        payload = record["payload"]
        provider = payload.get("provider")
        provider = provider if provider in ("understat", "sofascore") else "unknown"
        state = ("imported" if payload.get("origin") != "network" else
                 "observed_document" if payload.get("verified") is True else "fetch_failed")
        sources[provider + ":" + state] += 1
    for record in repository.list_records("feature_evidence"):
        payload = record["payload"]
        reason = payload.get("missing_reason")
        reason = reason if reason in (
            "upstream_availability_or_transform_unproven",
            "native_fact_alias_and_registered_transform_bindings_required") else "other_or_unspecified"
        features[reason] += 1
    observations = repository.list_records("feature_input_observation")
    candidates = repository.list_records("training_candidate")
    native_counts, native_gaps = Counter(), Counter()
    for record in repository.list_records("native_source_fact"):
        payload = record["payload"]
        provider = payload.get("provider")
        provider = provider if provider in ("understat", "sofascore") else "unknown"
        fact_type = payload.get("fact_type")
        fact_type = fact_type if fact_type in ("fixture", "lineup") else "unknown"
        native_counts[provider + ":" + fact_type] += 1
        for reason in payload.get("missing") or []:
            if reason in (
                    "canonical_identity_unproven", "90minute_score_period_unproven",
                    "90minute_score_missing", "lineup_confirmation_missing",
                    "native_fixture_kickoff_binding_required", "home_native_team_id_missing",
                    "away_native_team_id_missing", "home_lineup_empty", "away_lineup_empty",
                    "home_player_role_missing", "away_player_role_missing"):
                native_gaps[reason] += 1
    candidate_counts = Counter()
    for record in candidates:
        # Untrusted metadata never becomes output text.
        producer = record["payload"].get("producer")
        producer = producer if producer in (
            "train_joint_draw_models", "validate_draw_market_model") else "unknown"
        candidate_counts[producer + ":POSTHOC_EXPLORATION"] += 1
    return {"node_status_counts": dict(statuses), "node_timings": timing,
            "p95_is_load_acceptance": False, "delivery_status_counts": dict(deliveries),
            "market_capture_count": len(captures), "market_gap_codes": dict(gaps),
            "source_response_counts": dict(sources),
            "native_fact_record_counts": dict(native_counts),
            "native_fact_gap_counts": dict(native_gaps),
            "native_fact_observation_is_canonical_or_model_qualification": False,
            "source_document_observation_is_feature_qualification": False,
            "feature_gap_counts": dict(features), "feature_input_observation_count": len(observations),
            "training_candidate_counts": dict(candidate_counts),
            "inference_consumption_count": len(repository.list_records("inference_consumption")),
            "inference_observation_is_feature_qualification": False,
            "research_candidate_registration_is_model_activation": False,
            "simulation_exposure": exposure_report(repository),
            "retention": {"automatic_evidence_deletion": False,
                          "reason": "validation_and_disputes_not_closed"},
            "source_refresh_latency": {"available": False, "reason": "native_clock_coverage_incomplete"},
            "redaction": "counts_and_reason_codes_only"}
