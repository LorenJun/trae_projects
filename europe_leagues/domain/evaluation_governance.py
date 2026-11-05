"""证据核验后的模式/检查点分账和全赛程覆盖。旧认证时间不等价于在线交付。"""
from collections import Counter, defaultdict

from domain.evaluation_modes import checkpoint_sample, sample_eligibility
from domain.evidence_records import evidence_eligible
from domain.model_manifest import validate_manifest
from domain.prediction_evidence import metrics, probabilities, parse_time
from storage.revisions import digest


def _reference(repository, record_id):
    """未知连接器和损坏引用关闭认证，不降级成无所属元数据的正文读取。"""
    try:
        item = repository.get_record(record_id)
        return item if isinstance(item, dict) else None
    except (AttributeError, ValueError, OSError):
        return None


def verify_sample(record, repository, *, base_dir=None):
    eligibility = sample_eligibility(record)
    reasons = list(eligibility["reasons"])
    manifest = record.get("model_manifest")
    if base_dir is None and getattr(repository, "path", None) is not None:
        base_dir = repository.path.parents[2]
    if not validate_manifest(manifest, league=record.get("league"),
                             as_of=record.get("run_as_of"), base_dir=base_dir,
                             repository=repository)["passed"]:
        reasons.append("manifest_proof_invalid")
    evidence_ids = record.get("evidence_ids")
    if not isinstance(evidence_ids, list) or not evidence_ids:
        reasons.append("evidence_references_missing")
    else:
        for record_id in evidence_ids:
            item = _reference(repository, record_id)
            binding = (record.get("evidence_bindings") or {}).get(record_id)
            evidence = item.get("payload") if item else None
            if (not isinstance(binding, dict) or not item
                    or item.get("kind") not in ("market_evidence", "feature_evidence", "result_evidence")
                    or any(binding.get(key) != item.get(key) for key in ("kind", "entity", "payload_hash"))):
                reasons.append("evidence_binding_invalid")
            recorded = parse_time((item or {}).get("recorded_at"))
            as_of = parse_time(record.get("run_as_of"))
            if not recorded or not as_of or recorded > as_of:
                reasons.append("evidence_recorded_after_as_of")
            if not isinstance(evidence, dict) or not evidence_eligible(
                    evidence, as_of=record.get("run_as_of"), cutoff_date=record.get("historical_cutoff")):
                reasons.append("evidence_reference_unavailable")
            if item and item.get("kind") in ("feature_evidence", "result_evidence"):
                from domain.evidence_dependencies import feature_dependency_gate
                reference = {"record_id": record_id, "payload_hash": item["payload_hash"]}
                if not feature_dependency_gate(repository, reference, as_of=record.get("run_as_of"),
                                                cutoff_date=record.get("historical_cutoff"))["passed"]:
                    reasons.append("feature_dependency_closure_unqualified")
    if record.get("mode") == "LIVE_FROZEN":
        published = _reference(repository, record.get("publication_record_id"))
        delivery_id = record.get("delivery_event_id")
        delivered = _reference(repository, delivery_id) if delivery_id else None
        publication = published.get("payload") if published else None
        delivery = delivered.get("payload") if delivered else None
        prediction_id = record.get("prediction_id") or record.get("run_id")
        if (not published or published.get("kind") != "published_prediction"
                or published.get("entity") != prediction_id
                or not delivered or delivered.get("kind") != "delivery_event"
                or not isinstance(publication, dict) or not isinstance(delivery, dict)
                or delivery.get("status") != "DELIVERED"
                or delivery.get("record_id") != record.get("publication_record_id")
                or delivery.get("prediction_id") != prediction_id
                or (delivery.get("receipt") or {}).get("confirmed") is not True
                or not parse_time(delivery.get("at"))
                or parse_time(delivery.get("at")) != parse_time(record.get("delivered_at"))
                or not parse_time(publication.get("published_at"))
                or parse_time(publication.get("published_at")) != parse_time(record.get("published_at"))):
            reasons.append("delivery_reference_unproven")
        source = (publication or {}).get("source") or {}
        for key in ("fixture_id", "run_id", "run_as_of", "final_probabilities", "model_manifest"):
            if not record.get(key) or digest(source.get(key)) != digest(record.get(key)):
                reasons.append("publication_source_mismatch:" + key)
        for key in ("fixture_revision", "q_final", "evidence_ids", "evidence_bindings"):
            if key in source and digest(source.get(key)) != digest(record.get(key)):
                reasons.append("publication_source_mismatch:" + key)
    return {**eligibility, "eligible": not reasons, "reasons": list(dict.fromkeys(reasons))}


def coverage_report(fixtures, predictions, results, *, repository, checkpoint_plan):
    """checkpoint_plan为冻结列表，赛果不能参与版本选择。"""
    samples, coverage, groups = [], Counter(), defaultdict(list)
    fixture_ids = {fixture["fixture_id"] for fixture in fixtures}
    for fixture in fixtures:
        fixture_id = fixture["fixture_id"]
        rows = [row for row in predictions if row.get("fixture_id") == fixture_id]
        coverage["schedule"] += 1
        if not rows:
            coverage["unpredicted"] += 1
        for row in rows:
            coverage["blocked" if row.get("prediction_blocked") else "recorded"] += 1
        actual = results.get(fixture_id)
        if actual not in ("home", "draw", "away"):
            coverage["missing_result"] += 1
        valid = [row for row in rows if verify_sample(row, repository)["eligible"]]
        for plan in checkpoint_plan:
            selected = checkpoint_sample(valid, fixture_id=fixture_id, mode=plan["mode"],
                                         checkpoint=plan["checkpoint"], at=plan["at"])
            if selected is None:
                coverage["checkpoint_unqualified"] += 1
                continue
            sample = {"fixture_id": fixture_id, "mode": plan["mode"],
                      "checkpoint": plan["checkpoint"], "revision": selected.get("revision")}
            samples.append(sample)
            p = probabilities(selected.get("final_probabilities"))
            if p and actual in ("home", "draw", "away"):
                groups[(fixture.get("league"), plan["mode"], plan["checkpoint"])].append(
                    (p, ("home", "draw", "away").index(actual)))
    return {"coverage": dict(coverage), "selected_samples": samples,
            "orphan_predictions": sum(row.get("fixture_id") not in fixture_ids for row in predictions),
            "groups": [{"league": key[0], "mode": key[1], "checkpoint": key[2],
                        "metrics": metrics(rows)} for key, rows in sorted(groups.items())],
            "deployment_authorized": False}
