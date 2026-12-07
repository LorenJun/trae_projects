"""赛前证据验证与准确率诊断；不回填历史时间、不修改模型权重。"""

from datetime import datetime, timedelta, timezone
import math
from runtime.evidence_clock import BEIJING, parse_time
from domain.totals_settlement import totals_pick, settle_totals

OUTCOMES = ("home_win", "draw", "away_win")
WINNERS = ("home", "draw", "away")


def historical_eligibility(record):
    """Return a single fail-closed decision for every historical-data consumer."""
    if not isinstance(record, dict):
        return False, "invalid_record"
    full_prediction = (
        record.get("full_prediction")
        if isinstance(record.get("full_prediction"), dict)
        else {}
    )
    for candidate in (record, full_prediction):
        if str(candidate.get("historical_eligibility") or "").strip() == "quarantined":
            return False, str(
                candidate.get("historical_quarantine_reason")
                or candidate.get("market_quarantine_reason")
                or candidate.get("result_quarantine_reason")
                or "historical_quarantine"
            )
        if str(candidate.get("prediction_storage_status") or "").strip() == "blocked_shadow_prediction":
            return False, "blocked_shadow_prediction"
        if str(candidate.get("market_quality_status") or "").strip() == "incomplete_three_market":
            return False, "incomplete_three_market"
        if str(candidate.get("market_identity_status") or "").strip() == "quarantined":
            return False, str(
                candidate.get("market_quarantine_reason")
                or "market_identity_quarantined"
            )
        if str(candidate.get("status") or "").strip() in {"mismatch", "quarantined"}:
            return False, "quarantined_result"
        if str(candidate.get("identity_repair_status") or "").strip() == "quarantined_missing_identity":
            missing = str(candidate.get("identity_quarantine_reason") or "")
            if (
                not missing
                or (
                    "external_match_id" in missing
                    and "teams_match_id" in missing
                )
            ):
                return False, "quarantined_missing_identity"
    return True, "eligible"


def prematch_status(version):
    if not isinstance(version, dict) or version.get("evidence_schema") != 1:
        return "unverified_legacy"
    generated = parse_time(version.get("generated_at"))
    recorded = parse_time(version.get("recorded_at"))
    kickoff = parse_time(version.get("kickoff_at"))
    if not all((generated, recorded, kickoff)):
        return "missing_time"
    if generated > recorded:
        return "invalid_time_order"
    return "verified_prematch" if generated < kickoff and recorded < kickoff else "post_kickoff"


def persistence_time_gate(result, *, now=None, require_identity=False):
    """Recheck after inference; a prediction which crosses kickoff cannot be committed."""
    clock = now or datetime.now(BEIJING)
    clock = clock.replace(tzinfo=BEIJING) if clock.tzinfo is None else clock
    kickoff = parse_time(f'{result.get("match_date")}T{result.get("match_time")}')
    generated = parse_time(result.get("timestamp"))
    snapshot = result.get("market_snapshot") or {}
    captured = parse_time(snapshot.get("captured_at"))
    if not kickoff or not generated:
        reason = "missing_trusted_prediction_or_kickoff_time"
    elif generated > clock or clock >= kickoff or generated >= kickoff:
        reason = "prediction_crossed_kickoff"
    elif not captured or captured > generated or captured >= kickoff:
        reason = "missing_or_post_kickoff_market_capture"
    elif require_identity and snapshot.get("identity_verified") is not True:
        reason = "unverified_market_identity"
    else:
        return {"passed": True, "checked_at": clock.isoformat()}
    return {"passed": False, "reason": reason, "checked_at": clock.isoformat()}


def enforce_persistence_time_gate(result, *, require_identity=False):
    gate = persistence_time_gate(result, require_identity=require_identity)
    result["persistence_time_gate"] = gate
    if not gate["passed"]:
        from domain.market_quality import assess_full_real_market, block_prediction
        result.setdefault("market_quality_gate", assess_full_real_market(result.get("market_snapshot")))
        block_prediction(result, gate["reason"])
        result["market_quality_gate"]["temporal_reason"] = gate["reason"]
    return result


def probabilities(value):
    if not isinstance(value, dict):
        return None
    try:
        values = [float(value[key]) for key in OUTCOMES]
    except (KeyError, ValueError, TypeError):
        return None
    if any(not math.isfinite(p) or p < 0 or p > 1 for p in values):
        return None
    total = sum(values)
    if abs(total - 1) > 0.01:
        return None
    return [p / total for p in values]


def certified_prediction(entry, *, before_date=None):
    """Return only the frozen, time-verified prediction, never mutable replay fields."""
    if not isinstance(entry, dict):
        return None, "identity_conflict"
    eligible, reason = historical_eligibility(entry)
    if not eligible:
        return None, reason
    if entry.get("identity_conflicts"):
        return None, "identity_conflict"
    version = entry.get("prematch_prediction") or {}
    status = prematch_status(version)
    if status != "verified_prematch":
        return None, status
    kickoff = parse_time(version.get("kickoff_at"))
    match_date = str(entry.get("match_date") or "")[:10]
    if not match_date or kickoff.astimezone(BEIJING).date().isoformat() != match_date:
        return None, "match_date_mismatch"
    if before_date:
        try:
            cutoff = datetime.strptime(str(before_date)[:10], "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return None, "invalid_cutoff"
        if kickoff.astimezone(BEIJING).date() >= cutoff:
            return None, "on_or_after_cutoff"
    gate = version.get("market_quality_gate")
    if not isinstance(gate, dict) or gate.get("passed") is not True:
        return None, "prematch_missing_market_gate"
    return version, "verified_prematch"


def certified_evaluation_entries(archive, *, before_date):
    """每场采用最早记录的合格冻结版本；赛果冲突隔离，绝不按命中选择版本。"""
    from collections import Counter, defaultdict
    from runtime.match_ids import first_valid_external_match_id
    from collectors.aliasing import load_team_alias_map, normalize_team_name
    from domain.note_parsing import parse_score_to_winner

    groups = defaultdict(list)
    exclusions = Counter()
    aliases = load_team_alias_map()
    for archive_key, entry in archive.items():
        if not isinstance(entry, dict):
            exclusions["invalid_record"] += 1
            continue
        if entry.get("actual_winner") not in WINNERS:
            continue
        if entry.get("actual_score") and parse_score_to_winner(str(entry["actual_score"])) != entry["actual_winner"]:
            exclusions["score_winner_mismatch"] += 1
            continue
        version, status = certified_prediction(entry, before_date=before_date)
        if version is None:
            exclusions[status] += 1
            continue
        league = str(entry.get("league") or "")
        external = first_valid_external_match_id(entry.get("external_match_id"), entry.get("match_id"))
        home = normalize_team_name(league, entry.get("home_team"), aliases)
        away = normalize_team_name(league, entry.get("away_team"), aliases)
        key = (league, external) if external else (
            league, entry.get("match_date"), home, away,
        ) if home and away else ("archive_key", archive_key)
        groups[key].append((entry, version))
    selected = []
    for rows in groups.values():
        facts = {(entry.get("match_date"), entry.get("actual_winner")) for entry, _ in rows}
        scores = {str(entry.get("actual_score")).replace(" ", "") for entry, _ in rows if entry.get("actual_score")}
        if len(facts) > 1 or len(scores) > 1:
            exclusions["result_identity_conflict"] += len(rows)
            continue
        rows.sort(key=lambda row: (parse_time(row[1]["recorded_at"]), parse_time(row[1]["generated_at"])))
        first_entry, first_version = rows[0]
        if any(
            parse_time(version["recorded_at"]) == parse_time(first_version["recorded_at"])
            and version != first_version for _, version in rows[1:]
        ):
            exclusions["frozen_version_conflict"] += len(rows)
            continue
        selected.append((first_entry, first_version))
        exclusions["duplicate_match_versions"] += len(rows) - 1
    return selected, {key: value for key, value in exclusions.items() if value}


def metrics(records):
    if not records:
        return {"sample_count": 0}
    hits = sum(max(range(3), key=lambda i: p[i]) == y for p, y in records)
    return {
        "sample_count": len(records),
        "top1_hits": hits,
        "top1_accuracy": round(hits / len(records) * 100, 2),
        "brier": round(sum(sum((p[i] - int(i == y)) ** 2 for i in range(3)) for p, y in records) / len(records), 6),
        "nll": round(sum(-math.log(max(p[y], 1e-12)) for p, y in records) / len(records), 6),
    }


def build_diagnostics(samples, *, as_of_date=None):
    """同场配对比较与逐比赛日验证记录；阶段差值不代表因果消融收益。"""
    from collections import Counter, defaultdict

    statuses = Counter()
    leagues = {}
    for sample in samples.values():
        if not isinstance(sample, dict):
            statuses["invalid_record"] += 1
            continue
        if as_of_date and str(sample.get("match_date") or "") >= as_of_date:
            continue
        winner = sample.get("actual_winner")
        if winner not in WINNERS:
            continue
        version, status = certified_prediction(sample, before_date=as_of_date)
        statuses[status] += 1
        league = str(sample.get("league") or "unknown")
        state = leagues.setdefault(league, {
            "settled": 0, "confusion": {w: dict.fromkeys(WINNERS, 0) for w in WINNERS},
            "models": defaultdict(list), "pairs": defaultdict(list), "stages": defaultdict(list),
            "daily": defaultdict(list), "score_n": 0, "score_hit": 0,
            "ou": Counter(),
        })
        state["settled"] += 1
        predicted = sample.get("predicted_winner")
        if predicted in WINNERS:
            state["confusion"][predicted][winner] += 1
        if version is None:
            continue
        y = WINNERS.index(winner)
        final = probabilities(version.get("final_probabilities"))
        fusion = version.get("model_fusion_analysis") or {}
        candidates = dict(version.get("model_predictions") or {})
        candidates["model_only"] = fusion.get("stage1_model_only")
        candidates["market"] = (fusion.get("stage2_market_fusion") or {}).get("market_probs")
        candidates["market_fused"] = fusion.get("final")
        candidates["final"] = version.get("final_probabilities")
        for name, value in candidates.items():
            p = probabilities(value)
            if p is not None:
                state["models"][name].append((p, y))
                if final is not None and name != "final":
                    state["pairs"][name].append((p, final, y))
        if final is not None:
            state["daily"][sample["match_date"]].append((final, y))
        for entry in (version.get("adjustment_ledger") or {}).get("entries", []):
            before, after = probabilities(entry.get("before")), probabilities(entry.get("after"))
            if before is not None and after is not None and entry.get("accepted"):
                state["stages"][entry.get("stage", "unknown")].append((before, after, y))
        scores = [item[0] if isinstance(item, (list, tuple)) else item for item in version.get("top_scores", [])]
        if scores:
            state["score_n"] += 1
            state["score_hit"] += str(sample.get("actual_score")).replace(" ", "") in scores[:3]
        ou = version.get("over_under") or {}
        try:
            total = sum(int(x) for x in str(sample.get("actual_score")).split("-"))
            line = float(ou["line"])
            if not math.isfinite(line) or not ou.get("available", True):
                continue
            pick = totals_pick(ou)
            if pick is None:
                state["ou"]["neutral"] += 1
                continue
            label = settle_totals(total, line, pick["side"])["label"]
            state["ou"][label] += 1
        except (ValueError, TypeError, KeyError):
            state["ou"]["missing"] += 1

    def paired(rows):
        baseline = metrics([(a, y) for a, b, y in rows])
        final = metrics([(b, y) for a, b, y in rows])
        return {"before": baseline, "after": final,
                "top1_delta_points": round(final.get("top1_accuracy", 0) - baseline.get("top1_accuracy", 0), 2),
                "nll_delta": round(final.get("nll", 0) - baseline.get("nll", 0), 6)}

    output = {}
    for league, state in leagues.items():
        daily = []
        prior_n = 0
        for day, rows in sorted(state["daily"].items()):
            daily.append({"match_date": day, "prior_sample_count": prior_n, **metrics(rows)})
            prior_n += len(rows)
        output[league] = {
            "settled_samples": state["settled"],
            "legacy_confusion_predicted_rows_actual_columns": state["confusion"],
            "certified_models": {k: metrics(v) for k, v in state["models"].items()},
            "paired_baseline_to_final": {k: paired(v) for k, v in state["pairs"].items()},
            "stage_local_changes": {k: paired(v) for k, v in state["stages"].items()},
            "daily_validation": daily,
            "certified_score_top3": {"sample_count": state["score_n"], "hits": state["score_hit"]},
            "certified_ou_settlement": dict(state["ou"]),
        }
    return {
        "evidence_status": dict(statuses),
        "mode": "POSTHOC_EXPLORATION",
        "live_qualified_samples": 0,
        "qualification_reason": "legacy_prematch_checks_do_not_prove_v2_artifact_and_delivery",
        "identity_audit": [s["identity_conflicts"] for s in samples.values() if isinstance(s, dict) and s.get("identity_conflicts")],
        "by_league": output,
        "weight_changes_applied": False,
        "evaluation_note": "旧赛前认证仅证明旧契约，当前报表属于事后探索，不是2.0真实交付绩效。每日评估不拟合权重；阶段差值不是因果消融。调权仍需严格隔离同日的 expanding walk-forward。",
    }
