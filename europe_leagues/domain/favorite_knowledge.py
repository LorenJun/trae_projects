"""Immutable, evidence-bound upset/handicap observations; never training weights."""
from datetime import datetime, timezone
import gzip
from pathlib import Path

from domain.prediction_evidence import BEIJING, parse_time
from storage.revisions import RevisionRepository, digest

RULE_KIND = "favorite_anomaly_knowledge_rule"
CASE_KIND = "favorite_anomaly_knowledge_case"
RULE = {
    "schema": "favorite_anomaly_knowledge_v1",
    "text": "热门赢球不等于赢盘。分别计算胜平负、让球五态、赢球仍输盘概率、"
            "同公司让球定价偏差与赛前球队状态；国家队负荷必须有真实分钟及俱乐部首场证据。"
            "深盘小胜风险不直接等同胜平负爆冷，保留未命中信号和反例，等待前瞻验证。",
    "production_qualified": False, "training_eligible": False,
    "formal_probability_shift": 0, "national_causality_verified": False,
}


def context(base_dir, *, league, as_of, match_date):
    clock, target = parse_time(as_of), parse_time(match_date)
    result = {"rule_references": [], "case_references": [],
              "training_eligible": False, "formal_probability_shift": 0}
    if not base_dir or not clock or not target:
        return result
    repo = RevisionRepository(base_dir)
    for kind, key in ((RULE_KIND, "rule_references"), (CASE_KIND, "case_references")):
        for row in repo.list_records(kind):
            b = row["payload"]
            if parse_time(row["recorded_at"]) > clock:
                continue
            if kind == CASE_KIND:
                if (b["league_code"] != league or
                        parse_time(b["match_date"]).date() >= target.date() or
                        parse_time(row["recorded_at"]).astimezone(BEIJING).date() >= target.date()):
                    continue
            result[key].append({k: row[k] for k in ("record_id", "payload_hash")})
    return result


def verified_result(repository, linked, target, clock):
    """Reparse captured source bytes instead of trusting a copied review score."""
    from domain.fotmob_history import fixtures
    from domain.fotmob_runtime import resolve_batch
    from domain.prematch_increment import validate_sources
    row = repository.get_record(linked["record_id"])
    if not row or row["payload_hash"] != linked["payload_hash"] or parse_time(row["recorded_at"]) > parse_time(clock):
        raise ValueError("favorite_knowledge_result_reference_invalid")
    if row["kind"] == "prematch_information_result" and row["entity"] == target["id"]:
        b = row["payload"]
        if (b["source"].get("http_status") != 200
                or parse_time(b["source"].get("captured_at")) <= parse_time(target["kickoff"])):
            raise ValueError("favorite_knowledge_result_capture_invalid")
        validate_sources([b["source"]], b["evidence_directory"], cutoff=parse_time(clock))
        raw = gzip.decompress((Path(b["evidence_directory"])/b["source"]["raw_file"]).read_bytes())
        facts = fixtures(raw, target["league"], str(target["season"]).split("-")[0])
        fact = next((f for f in facts if f["native_event_id"] == target["id"].split(":")[-1]), None)
        if fact != b["fact"]:
            raise ValueError("favorite_knowledge_result_reparse_conflict")
    else:
        _, _, facts = resolve_batch(repository, linked, league=target["league"],
                                   season=str(target["season"]).split("-")[0], as_of=clock)
        fact = next((f for f in facts if f["native_event_id"] == target["id"].split(":")[-1]), None)
    if (not fact or fact["status"] != "finished" or fact["league"] != target["league"]
            or parse_time(fact["kickoff"]) != parse_time(target["kickoff"])
            or [fact["teams"][s]["team_id"] for s in ("home", "away")] !=
               [target["home_id"], target["away_id"]]):
        raise ValueError("favorite_knowledge_result_identity_conflict")
    return fact


def sync_review(base_dir, review, *, source_sha256):
    from domain.favorite_anomaly import observe, score_observation, KEYS
    from domain.league_trial_delivery import receipt
    repository = RevisionRepository(base_dir)
    clock = datetime.now(timezone.utc).isoformat()
    pending, seen = [], set()
    for case in review["rows"]:
        refs = case["candidate_trial_refs"]
        direction = receipt(repository, refs["direction"], "league_market_inference_receipt")["payload"]
        target = direction["calculated"]["target"]
        if target["id"] in seen:
            raise ValueError("favorite_knowledge_duplicate_target")
        seen.add(target["id"])
        fact = verified_result(repository, case["result_reference"], target, clock)
        h, a = fact["score"]["home"], fact["score"]["away"]
        if case["actual"] != f"{h}-{a}":
            raise ValueError("favorite_knowledge_review_score_conflict")
        projection = {"candidate_trial_refs": refs,
                      "final_probabilities": dict(zip(KEYS, case["model_probabilities"])),
                      "market_snapshot": direction["inputs"]["snapshot"]}
        anomaly = observe(base_dir, projection)
        label = 0 if h > a else 1 if h == a else 2
        model_top = max(range(3), key=case["model_probabilities"].__getitem__)
        body = {**RULE, "league_code": target["league"], "match_id": target["id"],
                "match_date": target["date"], "target": target, "match": case["match"],
                "actual_score": f"{h}-{a}", "actual_outcome": label,
                "wdl_prediction_missed": model_top != label,
                "result_reference": case["result_reference"], "result_fact": fact,
                "candidate_trial_refs": refs, "source_review_sha256": source_sha256,
                "diagnostic": anomaly, "retrospective": True,
                "diagnostic_qualification": "retrospective_development_not_prospective_validation",
                "actual_handicap": score_observation(anomaly, h, a) if anomaly.get("available") else None}
        pending.append(body)
    with repository.transaction() as conn:
        rule = repository.append_in_transaction(conn, RULE_KIND, RULE["schema"], RULE,
                                                idempotency_key=digest(RULE))
        cases = [repository.append_in_transaction(conn, CASE_KIND, b["match_id"], b,
                  idempotency_key=source_sha256) for b in pending]
    return {"rule_reference": rule, "case_references": cases, "case_count": len(cases),
            "diagnosed_count": sum(b["diagnostic"].get("available", False) for b in pending),
            "wdl_miss_count": sum(b["wdl_prediction_missed"] for b in pending),
            "retrospective": True, "production_qualified": False, "training_eligible": False}


def rag_documents(base_dir):
    from runtime.rag_store import _build_case_document
    documents = []
    for row in RevisionRepository(base_dir).list_records(CASE_KIND):
        b = row["payload"]
        base = {"match_id": b["match_id"], "archive_key": row["record_id"],
                "league_code": b["league_code"], "match_date": b["match_date"],
                "actual_score": b["actual_score"], "knowledge_available_at": row["recorded_at"],
                "knowledge_reference": {k: row[k] for k in ("record_id", "payload_hash")},
                "production_qualified": False, "training_eligible": False,
                "retrospective": True, "wdl_prediction_missed": b["wdl_prediction_missed"]}
        text = b["match"] + " 赛果 " + b["actual_score"] + " " + b["text"]
        text += " 胜平负预测未命中" if b["wdl_prediction_missed"] else " 胜平负预测命中（保留对照）"
        settled = b["actual_handicap"]
        if settled:
            text += " 让球实际结算 " + str(settled["actual_settlement"]["label"])
        documents.append(_build_case_document(base, "favorite_observation", text))
    return documents
