"""澳客首发/伤停的时点与身份核验；保留未确认阵容参考的独立语义。"""
import math
from urllib.parse import parse_qs, urlparse

from domain.lineup_quality import assess_lineup
from domain.prediction_evidence import parse_time

FEATURES = {
    "lineup": ["starting_value_logratio", "starting_share_logratio"],
    "injuries": ["injured_value_share_gap", "injured_count_gap"],
    "combined": ["starting_value_logratio", "starting_share_logratio",
                 "injured_value_share_gap", "injured_count_gap"],
    "comparison": ["starting_value_logratio", "starting_share_logratio"],
}


def _positive(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) and result > 0 else None


def extract(snapshot, *, kickoff, as_of_time):
    """不从父快照时间反推阵容时间，不将赛后名单当赛前名单。"""
    result = {"values": {}, "gates": {}, "schema": "okooo_market_roster_v1"}
    raw = snapshot.get("阵容")
    roster = raw if isinstance(raw, dict) else {}
    expected = str(snapshot.get("match_id") or "")
    captured, start, reference = map(parse_time, (roster.get("captured_at"), kickoff, as_of_time))
    reason = None
    if not isinstance(roster, dict) or not roster.get("found"):
        reason = "missing_roster"
    elif not captured:
        reason = "roster_capture_time_missing"
    elif not start or not reference:
        reason = "roster_reference_time_invalid"
    elif captured >= start:
        reason = "postkickoff_roster_capture"
    elif captured > reference:
        reason = "future_roster_capture"
    elif (reference-captured).total_seconds() > 6*3600:
        reason = "stale_roster_capture"
    declared = str(roster.get("match_id") or "")
    url = roster.get("source") or roster.get("url") or ""
    query_id = (parse_qs(urlparse(url).query).get("MatchID") or [""])[0]
    if not reason and (not expected or declared and declared != expected or
                       query_id != expected or urlparse(url).path != "/match/form.php"):
        reason = "roster_match_identity_conflict"
    result["evidence"] = {
        "match_id": expected, "roster_match_id": declared or query_id,
        "captured_at": roster.get("captured_at"), "kickoff": kickoff,
        "source": url, "lineup_type": roster.get("lineup_type") or "unverified",
        "parent_capture_inherited": False,
    }
    if reason:
        result["gates"] = {k: {"allowed": False, "reason": reason} for k in FEATURES}
        return result
    values = [_positive(roster.get(f"{side}_{field}_value_wan"))
              for side in ("home", "away") for field in ("starting", "squad")]
    h, hs, a, ass = values
    comparison = None
    comparison_reason = "starting_or_squad_value_missing"
    if all(v is not None for v in values) and h <= hs and a <= ass:
        comparison = [math.log(h/a), math.log((h/hs)/(a/ass))]
    elif all(v is not None for v in values):
        comparison_reason = "starting_value_exceeds_squad_source_conflict"
    quality = assess_lineup(roster, as_of_time=as_of_time, match_id=expected)
    result["gates"]["comparison"] = {
        "allowed": comparison is not None,
        "reason": "dated_prematch_comparison_unconfirmed" if comparison is not None
                  else comparison_reason,
    }
    if comparison is not None:
        result["values"]["comparison"] = comparison
    # Missing match_id may be proven by the source URL for comparison/absence,
    # but is not promoted to confirmation of the XI.
    confirmed = quality["allowed"] and comparison is not None
    result["gates"]["lineup"] = {"allowed": confirmed, "reason": quality["reason"]
                               if not quality["allowed"] else "confirmed_starting_values"}
    if confirmed:
        result["values"]["lineup"] = comparison
    absences, error = [], None
    for side, squad in (("home", hs), ("away", ass)):
        players = roster.get(f"{side}_injuries")
        count = roster.get(f"{side}_injury_count")
        # No absence list is only treated as zero when the same source explicitly says zero.
        if not isinstance(players, list):
            if count == 0:
                players = []
            else:
                error = "injury_player_list_missing"
                break
        # The page total includes doubtful rows too. Check the complete parsed
        # list before selecting definite absences; do not train on a partial list.
        if count is not None and count != len(players):
            error = "injury_player_count_source_conflict"
            break
        absent = [p for p in players if p.get("status") in ("injured", "suspended")]
        if any(p.get("status") not in ("injured", "suspended", "doubtful") for p in players):
            error = "injury_status_invalid"
            break
        prices = [_positive(p.get("value_wan")) for p in absent]
        if squad is None or any(v is None for v in prices):
            error = "injury_or_squad_value_missing"
            break
        absences.append((sum(prices)/squad, len(absent)))
    result["gates"]["injuries"] = {"allowed": error is None,
                                   "reason": error or "dated_prematch_player_absences"}
    if error is None:
        (hv, hn), (av, an) = absences
        result["values"]["injuries"] = [av-hv, (an-hn)/11]
    combined = confirmed and error is None
    result["gates"]["combined"] = {"allowed": combined,
                                   "reason": "confirmed_XI_and_absences" if combined else
                                             "lineup_or_injuries_unqualified"}
    if combined:
        result["values"]["combined"] = comparison+result["values"]["injuries"]
    return result


def apply_roster_model(base, roster, *, family, model):
    """市场候选的可复算修正入口；不合格/冷启动保持原模型，显式返回状态。"""
    if family not in FEATURES:
        raise ValueError("roster_feature_family_invalid")
    if (len(base) != 3 or any(not math.isfinite(p) or p <= 0 for p in base)
            or not math.isclose(sum(base), 1., abs_tol=1e-10)):
        raise ValueError("roster_base_probability_invalid")
    if not roster["gates"][family]["allowed"]:
        return list(base), "target_roster_unqualified"
    if not model.get("trained"):
        return list(base), "roster_training_coldstart"
    values = roster["values"][family]
    means, scales, beta = model["means"], model["scales"], model["beta"]
    if (len(values) != len(FEATURES[family]) or len(means) != len(values)
            or len(scales) != len(values) or len(beta) != len(values)+1
            or any(len(coef) != 3 for coef in beta)
            or any(not math.isfinite(v) for v in values+means+scales)
            or any(s <= 0 for s in scales)
            or any(not math.isfinite(v) for coef in beta for v in coef)):
        raise ValueError("roster_residual_model_invalid")
    x = [1.]+[(v-m)/s for v, m, s in zip(values, means, scales)]
    z = [math.log(base[k])+math.fsum(v*coef[k] for v, coef in zip(x, beta)) for k in range(3)]
    exp = [math.exp(v-max(z)) for v in z]
    return [v/math.fsum(exp) for v in exp], "roster_residual_executed"
