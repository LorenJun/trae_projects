"""Formal league-specific Bernoulli draw model with dated, auditable market inputs."""

from datetime import date
import json
import math
from pathlib import Path
from statistics import median

from domain.draw_classifier import fit, predict, outcome_probabilities, enrich, MARKET_KEYS
from domain.draw_research import euro, market_features
from domain.market_quality import assess_full_real_market
from domain.market_water import normalize_water_pair
from domain.prospective_validation import fingerprint

VERSION = "formal_draw_market_v1"
KEYS = (*MARKET_KEYS, "paired_draw_change", "favorite_water_change",
        "favorite_water_rise_fraction", "handicap_retreat", "total_line_drop",
        "low_balance_water_interaction")
LEAGUES = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")


def features(snapshot):
    """Read paired quotes; sign-crossing lines and unknown water formats are excluded."""
    if not assess_full_real_market(snapshot)["passed"]:
        raise ValueError("three_market_quality_gate")
    market, values, audit = market_features(snapshot)
    values = enrich(values, market)
    favorite = "home_water" if market[0] >= market[2] else "away_water"
    deltas, seen = [], set()
    for row in snapshot["欧赔"].get("companies") or []:
        company = row.get("company")
        if not company or company in seen or company == "9均":
            continue
        seen.add(company)
        try:
            pi, pf = euro(row["initial"]), euro(row["final"])
            deltas.append(pf[1] - pi[1])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    values["paired_draw_change"] = median(deltas) if len(deltas) >= 3 else None
    audit["euro_paired_n"] = len(deltas)
    waters, retreats, seen = [], [], set()
    for row in snapshot["亚值"].get("companies") or []:
        company = row.get("company")
        if not company or company in seen:
            continue
        seen.add(company)
        try:
            initial, final = row["initial"], row["final"]
            li, lf = float(initial["handicap_value"]), float(final["handicap_value"])
            if not all(math.isfinite(v) for v in (li, lf)) or li * lf < 0:
                continue
            retreats.append(abs(li) - abs(lf))
            # Do not infer format from a numeric range for a learned movement feature.
            if li != lf or not all(b.get("format") or b.get("water_format")
                                   for b in (initial, final)):
                continue
            pi = normalize_water_pair(initial, ("home_water", "away_water"))
            pf = normalize_water_pair(final, ("home_water", "away_water"))
            if pi["available"] and pf["available"] and pi["format"] == pf["format"]:
                waters.append(pf[favorite + "_decimal"] - pi[favorite + "_decimal"])
        except (KeyError, TypeError, ValueError):
            continue
    values["handicap_retreat"] = median(retreats) if len(retreats) >= 3 else None
    values["favorite_water_change"] = median(waters) if len(waters) >= 3 else None
    values["favorite_water_rise_fraction"] = (
        sum(v > 0 for v in waters)/len(waters) if len(waters) >= 3 else None)
    water = values["favorite_water_change"]
    values["low_balance_water_interaction"] = (
        values["low_balanced"] * water if water is not None else None)
    audit.update(favorite=favorite, same_line_water_n=len(waters),
                 paired_asian_line_n=len(retreats))
    return market, {k: values.get(k) for k in KEYS}, audit


def pattern(values):
    """Fixed broad buckets, with sample/error eligibility measured only before cutoff."""
    return (
        bool(values["low_balanced"]),
        bool((values.get("favorite_water_change") or 0) >= .10
             and (values.get("favorite_water_rise_fraction") or 0) >= .60),
        bool((values.get("paired_draw_change") or 0) > 0),
    )


def candidate(rows, *, league, cutoff, values, baseline, feature_keys=KEYS):
    """Fit an unweighted draw likelihood; never force a label independently of its mass."""
    artifact = fit(rows, league=league, cutoff=cutoff, arm="common_market",
                   feature_keys=feature_keys)
    if artifact is None:
        return None, {"available": False, "reason": "insufficient_league_training"}
    q = predict(values, artifact, league=league, cutoff=cutoff)
    prior = [r for r in rows if r["league"] == league and r["date"] < cutoff
             and pattern(r["features"]) == pattern(values)]
    misses = sum(max(range(3), key=r["market"].__getitem__) != r["y"] for r in prior)
    eligible = len(prior) >= 3 and misses / len(prior) >= .45
    p = outcome_probabilities(q, baseline)
    return p, {
        "available": True, "reason": "learned_league_draw_probability",
        "draw_probability": q, "probabilities": dict(zip(("home_win", "draw", "away_win"), p)),
        "features": values, "artifact": artifact, "pattern": list(pattern(values)),
        "pattern_n": len(prior), "pattern_misses": misses,
        "pattern_miss_rate": misses/len(prior) if prior else None,
        "pattern_baseline": "prematch_market_argmax",
        "adjustment_eligible": eligible,
        "allow_flip": eligible and max(range(3), key=p.__getitem__) == 1,
        "training_cutoff_exclusive": cutoff,
        "training_max_date": artifact["training_max_date"],
        "training_n": artifact["training_n"],
        "advice": "热门方弱化也可能导向冷负；平局模型首选与综合首选分开展示，按最终概率控制风险。",
        "important_note": "正式启用实验模型；历史条件研究尚不构成未来命中率保证。",
    }


class DrawMarketModel:
    def __init__(self, base_dir):
        self.base = Path(base_dir)
        self._cache = {}
        self._validation_cache = {}

    def candidate(self, *, league, cutoff, snapshot, baseline, home=None, away=None):
        diag = {"version": VERSION, "status": "inactive", "applied": False}
        try:
            date.fromisoformat(cutoff)
            from storage.frozen_inputs import read_text, snapshot_state
            frozen = snapshot_state()
            if frozen is not None:
                manifest = frozen.get("manifest") or {}
                registered = (manifest.get("parameters") or {}).get("draw_market_artifact") or {}
                acceptance = manifest.get("acceptance") or {}
                if (registered.get("qualified") is not True
                        or registered.get("evaluation_plan_id") != acceptance.get("evaluation_plan_id")
                        or acceptance.get("passed") is not True
                        or acceptance.get("mode") != "LIVE_FROZEN"):
                    return None, {**diag, "reason": "registered_draw_artifact_unqualified"}
                from domain.model_manifest import validate_manifest
                from domain.prediction_evidence import parse_time
                clock = parse_time(manifest.get("activated_at"))
                if not clock or not validate_manifest(
                        manifest, league=league, as_of=frozen.get("run_as_of") or cutoff,
                        base_dir=str(self.base))["passed"]:
                    return None, {**diag, "reason": "registered_draw_manifest_invalid"}
                artifact = registered.get("artifact") or {}
                market, values, audit = features(snapshot)
                # 登记的是市场残差基线；其他训练家族需各自适配，不能用zip静默截断。
                from domain.draw_classifier import predict
                q = predict(values, artifact, league=league, cutoff=cutoff, registered=True)
                return dict(zip(("home_win", "draw", "away_win"), outcome_probabilities(q, baseline))), {
                    **diag, "available": True, "status": "registered_inference",
                    "draw_probability": q, "market": market, "comparison_audit": audit,
                    "baseline": list(baseline), "allow_flip": registered.get("allow_flip") is True,
                    "artifact_version": artifact.get("version"), "training_at_runtime": False}
            policy = json.loads(read_text(self.base/"config/draw_market_model.json"))
            if not policy["enabled"] or league not in policy["leagues"]:
                return None, {**diag, "reason": "disabled_by_policy"}
            if cutoff < policy["available_from"]:
                return None, {**diag, "reason": "before_model_availability"}
            if not snapshot.get("match_id"):
                raise ValueError("missing_market_identity")
            if snapshot.get("match_date") and str(snapshot["match_date"])[:10] != cutoff:
                raise ValueError("market_date_mismatch")
            data = json.loads(read_text(self.base/"config/draw_market_training_2026-27.json"))
            if cutoff < data["available_from"]:
                return None, {**diag, "reason": "before_training_availability"}
            rows = data["rows"]
            if (data["schema"] != VERSION or fingerprint(rows) != data["rows_sha256"]
                    or data["rows_sha256"] != policy["training_sha256"]):
                raise ValueError("training_integrity_mismatch")
            # Fresh, certified freezes may extend the bootstrap. Mutable replay fields
            # never qualify as learning evidence; whole cutoff day stays excluded.
            from domain.prediction_evidence import certified_evaluation_entries
            from storage import PredictionArchiveStore
            entries, _ = certified_evaluation_entries(
                PredictionArchiveStore(str(self.base)).load(), before_date=cutoff)
            joint = policy.get("joint_model_enabled", False)
            from domain.draw_joint_model import (PROFILES,
                                                prior_validation, ranked_candidate,
                                                version_for_league, history_ready)
            if joint:
                if (data.get("feature_profiles") != {k: list(v) for k, v in PROFILES.items()}
                        or data.get("history_version") != "current_season_draw_history_v1"):
                    raise ValueError("joint_feature_schema_mismatch")
                from domain.draw_history import ADAPTIVE_PACE_LEAGUES, ADAPTIVE_PACE_VERSION
                if league in ADAPTIVE_PACE_LEAGUES and (
                        data.get("adaptive_pace_version") != ADAPTIVE_PACE_VERSION
                        or policy.get("adaptive_pace_version") != ADAPTIVE_PACE_VERSION):
                    raise ValueError("adaptive_pace_training_schema_mismatch")
                diag["version"] = version_for_league(league)
                diag["joint_applied"] = False
            ids = {r["id"] for r in rows}
            for entry, frozen in entries:
                learned = frozen.get("draw_market_model") or {}
                if (learned.get("version") != diag["version"] or not learned.get("available")
                        or learned.get("training_stage") == "early_market_intercept"
                        or entry["match_id"] in ids):
                    continue
                if joint and not history_ready(league, learned.get("history_audit")):
                    continue
                from domain.prospective_validation import execution_status
                if execution_status(frozen, entry) != "verified_execution":
                    continue
                state = learned.get("validation_state") or {}
                state_hash = (frozen["execution_provenance"]["stages"]
                              .get("_draw_validation_state") or {}).get("sha256")
                if not state_hash or state_hash != state.get("sha256"):
                    continue
                f = learned.get("features")
                m = learned.get("market")
                if not isinstance(f, dict) or not isinstance(m, list) or len(m) != 3:
                    continue
                rows.append({"id": entry["match_id"], "league": entry["league"],
                             "external_id": entry.get("external_match_id"),
                             "date": entry["match_date"], "features": f, "market": m,
                             "baseline": learned.get("baseline"),
                             "validation_state": learned.get("validation_state"),
                             "execution_state_sha256": state_hash,
                             "history_audit": learned.get("history_audit"),
                             "y": ("home", "draw", "away").index(entry["actual_winner"]),
                             "source": "certified_prematch_freeze"})
                ids.add(entry["match_id"])
            market, values, audit = features(snapshot)
            history_audit = None
            if joint:
                from domain.draw_history import DrawHistoryProvider
                if not home or not away:
                    raise ValueError("missing_joint_team_identity")
                historical, history_audit = DrawHistoryProvider(self.base).features(
                    league=league, home=home, away=away, cutoff=cutoff)
                values.update(historical)
            # Cache only exact training prefixes and feature/baseline inputs, never by day alone.
            prefix = [r for r in rows if r["league"] == league and r["date"] < cutoff]
            key = fingerprint([league, cutoff, prefix, values, baseline])
            if key not in self._cache:
                self._cache[key] = candidate(rows, league=league, cutoff=cutoff,
                                              values=values, baseline=baseline,
                                              feature_keys=PROFILES[league] if joint else KEYS)
                if len(self._cache) > 64:
                    self._cache.pop(next(iter(self._cache)))
            p, learned = self._cache[key]
            diag.update(learned, status="formal_monitored", market=market,
                        comparison_audit=audit, training_sha256=fingerprint(prefix),
                        baseline=list(baseline))
            if p is None:
                if joint:
                    from domain.draw_joint_model import early_training_candidate
                    early, early_diag = early_training_candidate(
                        rows, league=league, cutoff=cutoff, values=values, baseline=baseline)
                    diag.update(history_audit=history_audit,
                                input_feature_profile=list(PROFILES[league]))
                    if early is not None:
                        diag.update(early_diag, joint_probabilities=early_diag["probabilities"],
                                    training_model_version=early_diag["artifact"]["version"])
                return None, diag
            if joint:
                ranked, ranking_diag = ranked_candidate(
                    rows, league=league, cutoff=cutoff, values=values, baseline=baseline)
                diag["residual_ranking"] = ranking_diag
                if ranked is not None:
                    diag.update(previous_joint_probabilities=diag["probabilities"],
                                previous_joint_artifact=diag["artifact"],
                                probabilities=ranking_diag["probabilities"],
                                draw_probability=ranking_diag["draw_probability"],
                                artifact=ranking_diag["artifact"],
                                allow_flip=diag["adjustment_eligible"]
                                    and max(range(3), key=ranked.__getitem__) == 1)
                    p = ranked
                validation_key = fingerprint([league, cutoff, prefix, PROFILES[league]])
                if validation_key not in self._validation_cache:
                    self._validation_cache[validation_key] = prior_validation(
                        rows, league=league, cutoff=cutoff)[0]
                    if len(self._validation_cache) > 64:
                        self._validation_cache.pop(next(iter(self._validation_cache)))
                gate = self._validation_cache[validation_key]
                diag.update(history_audit=history_audit,
                            input_feature_profile=list(PROFILES[league]),
                            feature_profile=ranking_diag.get("feature_profile", list(PROFILES[league])),
                            joint_qualification=gate, joint_probabilities=diag["probabilities"],
                            important_note="真实攻防/xG按赛前日期截断；未通过联合验收时不调权，历史重建不代表实战提升。")
                if not (gate.get("deployment_authorized", gate["passed"])
                        and history_ready(league, history_audit)):
                    diag["joint_reason"] = (
                        "missing_recent_real_goals_or_xg"
                        if not all(history_audit["availability"].values())
                        else "missing_early_season_pace"
                        if not history_ready(league, history_audit) else gate["reason"])
                    if league == "la_liga":
                        p, legacy = candidate(rows, league=league, cutoff=cutoff,
                                              values=values, baseline=baseline)
                        diag.update(selected_model=VERSION, selected_draw_probability=legacy.get("draw_probability"),
                                    selected_probabilities=legacy.get("probabilities"),
                                    selected_artifact=legacy.get("artifact"),
                                    allow_flip=legacy.get("allow_flip", False),
                                    adjustment_eligible=legacy.get("adjustment_eligible", False))
                    else:
                        return None, {**diag, "reason": diag["joint_reason"],
                                      "selected_model": "existing_final_probabilities"}
                else:
                    if ranked is None:
                        return None, {**diag, "reason": "missing_residual_ranking"}
                    diag["selected_model"] = version_for_league(league)
            if league not in policy.get("adjustment_leagues", []):
                return None, {**diag, "reason": "league_probability_adjustment_not_enabled"}
            if not diag["adjustment_eligible"]:
                return None, {**diag, "reason": "pattern_evidence_insufficient"}
            return dict(zip(("home_win", "draw", "away_win"), p)), diag
        except (OSError, KeyError, TypeError, ValueError, OverflowError) as exc:
            return None, {**diag, "reason": str(exc)}
