"""Prospective return-load features and separate 1X2/AH protection tolerances."""
from copy import deepcopy
from datetime import timedelta, timezone
import gzip
from pathlib import Path

from collectors.fotmob_international import player_observation
from collectors.fotmob_prematch import match_context, team_schedule
from domain.fotmob_history import LEAGUES, page
from domain.prediction_evidence import BEIJING, parse_time
from domain.selection_solver import SelectionConstraints, solve_selection

POLICY = {"schema": "international_return_guard_v1", "heavy_minutes": 120,
          "recent_hours": 120, "minimum_heavy_starters": 4,
          "deep_handicap": 1., "semantics": "risk_tolerances_not_fitted_effect",
          "probability_shift": 0, "travel_or_arrival_assumed": False}


def validate(context, target):
    """Reparse hash-checked captured bytes; caller-derived load flags are not evidence."""
    load = context.get("international_player_load") or {}
    if not any((load.get("players") or {}).values()):
        return
    root = Path(context["evidence_directory"]).resolve()
    def raw(source):
        path = (root/source["raw_file"]).resolve()
        if not path.is_relative_to(root):
            raise ValueError("international_source_path_conflict")
        if {k: v for k, v in source.items() if k != "redirect_source"} not in context["sources"]:
            raise ValueError("international_source_not_in_capture")
        return page(gzip.decompress(path.read_bytes()))
    native = context["match_context"]
    data = raw(native["source"])
    native_target = {"native_event_id": str(target["id"]).split(":")[-1],
                     "native_competition": str(LEAGUES[target["league"]][0]),
                     "kickoff": parse_time(target["kickoff"]).astimezone(timezone.utc).isoformat(),
                     "teams": {s: {"team_id": str(target[s+"_id"])} for s in ("home", "away")}}
    if match_context(data, native_target, native["source"]) != native:
        raise ValueError("international_lineup_raw_binding_conflict")
    for schedule in context.get("schedules", []):
        if team_schedule(raw(schedule["source"]), schedule["team_id"],
                         native_target, schedule["source"]) != schedule:
            raise ValueError("international_schedule_raw_binding_conflict")
    for side in ("home", "away"):
        for observation in (load.get("players") or {}).get(side, []):
            rebuilt = player_observation(raw(observation["source"]), observation["player_id"],
                                         target[side+"_id"], target, observation["source"])
            if rebuilt != observation:
                raise ValueError("international_player_raw_binding_conflict")


def observe(context, target, *, as_of):
    load = context.get("international_player_load") or {}
    native = context.get("match_context") or {}
    missing = {"available": False, "reason": "missing_verified_player_load", "values": None,
               "sides": {}, "policy": POLICY}
    clock, kickoff = parse_time(as_of), parse_time(target["kickoff"])
    captured = parse_time(native.get("captured_at"))
    if not clock or not captured or not captured <= clock < kickoff or not native.get("identity_verified"):
        return missing
    day = kickoff.astimezone(BEIJING).replace(hour=0, minute=0, second=0, microsecond=0)
    sides = {}
    for side in ("home", "away"):
        team = (native.get("teams") or {}).get(side) or {}
        expected = list(map(str, team.get("starter_ids") or []))
        players = (load.get("players") or {}).get(side) or []
        valid = []
        seen = set()
        for p in players:
            source = p.get("source") or {}
            when = parse_time(source.get("captured_at"))
            start = parse_time((p.get("coverage") or {}).get("start"))
            end = parse_time((p.get("coverage") or {}).get("end"))
            if (not when or when > clock or not start or not end
                    or start > day-timedelta(days=14) or end < day
                    or str(p.get("player_id")) not in expected or p["player_id"] in seen
                    or str(p.get("club_id")) != str(target[side+"_id"]) or not p.get("available")):
                return {**missing, "reason": "player_load_binding_conflict"}
            seen.add(p["player_id"])
            valid.append(p)
        schedule = next((s for s in context.get("schedules", [])
                         if str(s.get("team_id")) == str(target[side+"_id"])), None)
        if schedule:
            sc = parse_time((schedule.get("source") or {}).get("captured_at"))
            start, end = parse_time(schedule.get("start")), parse_time(schedule.get("end"))
            if (not sc or sc > clock or not start or start > day-timedelta(days=14)
                    or not end or end < day):
                schedule = None
        first_return, heavy = [], []
        for p in valid:
            last = parse_time(p.get("last_national_kickoff"))
            hours = p.get("hours_since_national_kickoff")
            if (not last or not day-timedelta(days=14) <= last < day or hours is None
                    or hours != (kickoff-last).total_seconds()/3600
                    or not 0 < hours <= POLICY["recent_hours"]):
                continue
            if not schedule:
                continue
            # Any club fixture after duty breaks first-return status, even if player rested.
            after = [e for e in schedule["events"] if last < parse_time(e["kickoff"]) < day]
            unresolved = any(e["status"] != "finished" for e in schedule["events"])
            if after or unresolved:
                continue
            first_return.append(p)
            if p["minutes_14d"] >= POLICY["heavy_minutes"]:
                heavy.append(p["player_id"])
        sides[side] = {"observed_players": len(valid), "expected_players": len(expected),
                       "club_schedule_available": schedule is not None,
                       "minutes_14d_lower_bound": sum(p["minutes_14d"] for p in valid),
                       "first_return_players": [p["player_id"] for p in first_return],
                       "heavy_first_return_players": heavy,
                       "missing_players": [p for p in expected if p not in seen]}
    complete = bool(native.get("confirmed_xi_available") and load.get("confirmed_xi")
                    and all(len(set((native["teams"][s]["starter_ids"]))) == 11
                            and sides[s]["observed_players"] == 11
                            and sides[s]["club_schedule_available"] for s in sides))
    values = []
    for side in ("home", "away"):
        s = sides[side]
        values.extend([s["minutes_14d_lower_bound"]/990., len(s["first_return_players"])/11.,
                       len(s["heavy_first_return_players"])/11.])
    return {"available": complete, "reason": "verified_confirmed_xi_load" if complete else
            "partial_or_predicted_xi_load", "values": values if complete else None,
            "sides": sides, "confirmed_xi": native.get("confirmed_xi_available") is True,
            "policy": POLICY, "arrival_time": None, "travel_hours": None}


def risk(projection, observation):
    probs = projection["final_probabilities"]
    keys = ("home_win", "draw", "away_win")
    top = max(keys, key=probs.get)
    side = {"home_win": "home", "away_win": "away"}.get(top)
    count = len(observation.get("sides", {}).get(side, {}).get("heavy_first_return_players", []))
    triggered = bool(side and observation.get("confirmed_xi")
                     and count >= POLICY["minimum_heavy_starters"])
    final = (projection.get("market_snapshot", {}).get("亚值") or {}).get("final") or {}
    line = final.get("handicap_value", final.get("handicap"))
    try:
        line = float(line)
        # Native selector convention: negative = home gives, positive = away gives.
        deep = triggered and ((side == "home" and line <= -POLICY["deep_handicap"])
                              or (side == "away" and line >= POLICY["deep_handicap"]))
    except (TypeError, ValueError):
        line, deep = None, False
    return {"policy": POLICY, "triggered": triggered, "favorite_side": side,
            "heavy_starters_lower_bound": count, "forbid_single": triggered,
            "deep_handicap": bool(deep), "asian_line": line,
            "wdl_probabilities": deepcopy(probs), "probability_adjustment_applied": False,
            "important_tip": ("国家队归来首场：禁止单胆，至少保护第二概率方向。" if triggered else
                              "国家队负荷证据不足或未达保护阈值，不能推断已充分休息。"),
            "asian_advice": ("深盘单独回避追穿；赢球概率不能代替赢盘概率。" if deep else
                             "胜平负与亚洲盘分别判断；国家队出场不等于输盘。")}


def protect(policy, probabilities, receipt):
    result = deepcopy(policy)
    result["international_return_risk"] = deepcopy(receipt)
    if not receipt["triggered"] or not result.get("available"):
        return result
    labels = {"home_win": "主胜", "draw": "平局", "away_win": "客胜"}
    ranked = [labels[k] for k in sorted(probabilities, key=probabilities.get, reverse=True)]
    original = result["selection_constraints"]
    mandatory = list(dict.fromkeys(original["mandatory_labels"]+ranked[:2]))
    solved = solve_selection(SelectionConstraints(
        minimum_count=max(2, original["minimum_count"]), maximum_count=3,
        mandatory_labels=tuple(mandatory),
        ranking=tuple(dict.fromkeys(result["selections"]+ranked))))
    if solved["status"] != "complete":
        raise ValueError("international_return_selection_conflict")
    codes = [{"主胜": "3", "平局": "1", "客胜": "0"}[s] for s in solved["selections"]]
    result.update(selections=solved["selections"], selection_codes=codes,
                  required_cover_codes=codes, minimum_selection_count=len(codes),
                  forbid_single=True, single_allowed=False, selection_solver=solved,
                  selection_constraints={**original, "minimum_count": max(2, original["minimum_count"]),
                                         "mandatory_labels": mandatory},
                  reasons=[receipt["important_tip"], receipt["asian_advice"]]+result.get("reasons", []),
                  advice="国家队归来保护：至少选"+"/".join(codes))
    if result["action"] not in ("avoid", "exclude_or_cover"):
        result["action"] = "double_required" if len(codes) == 2 else "triple_required"
    tail = result.get("tail_audit")
    if tail:
        omitted = {labels[k]: v for k, v in probabilities.items() if labels[k] not in solved["selections"]}
        tail.update(remaining_probability=sum(omitted.values()), omitted_probabilities=omitted,
                    draw_omitted="平局" not in solved["selections"], mandatory_labels=mandatory,
                    mandatory_covers_passed=True)
    return result
