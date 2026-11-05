"""审计真实FotMob射门与事件并生成严格前日球队窗口；不倒签历史可用时间。"""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from domain.fotmob_history import page, match
from domain.prediction_evidence import BEIJING, parse_time

SITUATIONS = {"RegularPlay", "FromCorner", "FastBreak", "FreeKick", "SetPiece",
              "ThrowInSetPiece", "IndividualPlay", "Penalty"}
SET_PIECES = {"FromCorner", "FreeKick", "SetPiece", "ThrowInSetPiece"}
POLICY = {
    "schema": "fotmob_clean_shot_history_research_v1",
    "raw_hash_identity_and_published_xg": "verified_against_frozen_facts",
    "np_xg": "sum_of_shot_expectedGoals_excluding_Penalty_not_published_team_xg",
    "own_goals_without_xg": "exclude_from_shot_sums_keep_goal_transition_not_zero_fill",
    "game_state": "goal_and_red_card_event_timeline",
    "event_ambiguity": "exclude_all_shots_in_same_regulation_minute_as_any_goal_or_red_card",
    "regulation_exposure": "0_to90_without_added_time_proxy_not_exact_playing_seconds",
    "equal_manpower": "eleven_versus_eleven_only_not_ten_versus_ten",
    "goal_transition": "newScore_recomputed_to_final_score",
    "window": "same_league_team_ID_strictly_previous_Beijing_day_max10",
    "old_season_weight": .25, "time_decay_days": 180,
    "minimum_prior_games_per_team": 3,
    "historical_research": True, "prematch_available_claimed": False,
    "production_activation": False,
}


def read(path):
    return json.loads(Path(path).read_text())


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def number(value):
    n = float(value)
    if not math.isfinite(n) or n < 0:
        raise ValueError("shot_value_invalid")
    return n


def clock(event):
    minute = number(event["time"])
    added = number(event.get("overloadTime") or 0)
    if minute > 90:
        raise ValueError("regulation_event_time_invalid")
    return minute + added / (1000 + added)


def extract(fact, raw):
    expected = {k: v for k, v in fact.items() if k != "source"}
    if match(raw, expected) != expected:
        raise ValueError("frozen_fact_reparse_conflict")
    content = page(raw)["content"]
    shots = (content.get("shotmap") or {}).get("shots")
    events = ((content.get("matchFacts") or {}).get("events") or {}).get("events")
    if not isinstance(shots, list) or not shots or not isinstance(events, list):
        raise ValueError("raw_shots_or_events_missing")
    teams = [fact["teams"][s]["team_id"] for s in ("home", "away")]
    rows = []
    own_goals_without_xg = []
    shot_ids = set()
    for s in shots:
        if s.get("period") not in ("FirstHalf", "SecondHalf") or s.get("situation") not in SITUATIONS:
            raise ValueError("shot_enum_unverified")
        if str(s.get("teamId")) not in teams or s.get("id") in shot_ids:
            raise ValueError("shot_team_or_duplicate_conflict")
        shot_ids.add(s["id"])
        if s.get("expectedGoals") is None:
            if s.get("isOwnGoal") is True:
                own_goals_without_xg.append(s["id"])
                continue
            raise ValueError("non_own_goal_shot_xg_missing")
        minute = number(s["min"])
        added = number(s.get("minAdded") or 0)
        if minute > 90:
            raise ValueError("shot_clock_invalid")
        rows.append({"side": teams.index(str(s["teamId"])), "xg": number(s["expectedGoals"]),
                     "minute": minute, "clock": minute + added / (1000 + added),
                     "situation": s["situation"]})
    transitions, red_events, ambiguous = [], [], set()
    event_ids = set()
    cards = Counter()
    for e in events:
        if e.get("type") == "Card":
            cards[str(e.get("card"))] += 1
            if e.get("card") not in ("Yellow", "Red", "YellowRed"):
                raise ValueError("card_enum_unverified")
        if e.get("type") != "Goal" and not (
                e.get("type") == "Card" and e.get("card") in ("Red", "YellowRed")):
            continue
        if e.get("isPenaltyShootoutEvent"):
            raise ValueError("shootout_not_league_regulation")
        if e.get("eventId") in event_ids:
            raise ValueError("event_duplicate_conflict")
        event_ids.add(e.get("eventId"))
        t = clock(e)
        ambiguous.add(float(e["time"]))
        if e["type"] == "Goal":
            new = list(e["newScore"])
            transitions.append({"clock": t, "new": new})
        else:
            if not isinstance(e.get("isHome"), bool):
                raise ValueError("red_card_side_unverified")
            red_events.append({"clock": t, "side": 0 if e["isHome"] else 1})
    transitions.sort(key=lambda e: e["clock"])
    current = [0, 0]
    for e in transitions:
        new = e["new"]
        diff = [new[k] - current[k] for k in range(2)]
        if sum(diff) != 1 or sorted(diff) != [0, 1]:
            raise ValueError("goal_score_transition_conflict")
        current = new
    if current != [fact["score"][s] for s in ("home", "away")]:
        raise ValueError("event_final_score_conflict")
    stats = [{k: 0. for k in ("shot_xg", "np_xg", "setpiece_xg", "openplay_xg",
                              "eleven_np_xg", "tied_np_xg", "eligible_xg", "ambiguous_xg")}
             for _ in teams]
    tied_minutes = 0.
    previous_time, previous_score = 0., [0, 0]
    for e in transitions:
        time = min(90., e["clock"] // 1)
        if previous_score[0] == previous_score[1]:
            tied_minutes += max(0., time - previous_time)
        previous_time, previous_score = time, e["new"]
    if previous_score[0] == previous_score[1]:
        tied_minutes += 90 - previous_time
    eleven_minutes = min([90., *[min(90., e["clock"] // 1) for e in red_events]])
    for s in rows:
        st = stats[s["side"]]
        st["shot_xg"] += s["xg"]
        if s["situation"] != "Penalty":
            st["np_xg"] += s["xg"]
        if s["situation"] in SET_PIECES:
            st["setpiece_xg"] += s["xg"]
        elif s["situation"] != "Penalty":
            st["openplay_xg"] += s["xg"]
        if s["minute"] in ambiguous:
            st["ambiguous_xg"] += s["xg"]
            continue
        st["eligible_xg"] += s["xg"]
        score_before = [0, 0]
        for e in transitions:
            if e["clock"] < s["clock"]:
                score_before = e["new"]
        if s["situation"] != "Penalty":
            if not any(e["clock"] < s["clock"] for e in red_events):
                st["eleven_np_xg"] += s["xg"]
            if score_before[0] == score_before[1]:
                st["tied_np_xg"] += s["xg"]
    for st in stats:
        if st["np_xg"] > st["shot_xg"] + 1e-10 or st["eleven_np_xg"] > st["np_xg"] + 1e-10:
            raise ValueError("shot_subset_conflict")
    diagnostic_error = max(abs(stats[k]["shot_xg"] - fact["shot_xg_sum_diagnostic"][s])
                           for k, s in enumerate(("home", "away")))
    if diagnostic_error > 1e-10:
        raise ValueError("shot_sum_diagnostic_conflict")
    return {"id": "fotmob:" + fact["native_event_id"], "league": fact["league"],
            "season": fact["native_season"],
            "date": parse_time(fact["kickoff"]).astimezone(BEIJING).date().isoformat(),
            "teams": teams, "kickoff": fact["kickoff"], "stats": stats,
            "shots": len(rows), "red_cards": len(red_events),
            "own_goals_without_xg_excluded": own_goals_without_xg,
            "penalty_shots": sum(s["situation"] == "Penalty" for s in rows),
            "ambiguous_shots": sum(s["minute"] in ambiguous for s in rows),
            "eleven_regulation_minutes_proxy": eleven_minutes,
            "tied_regulation_minutes_proxy": tied_minutes,
            "card_enums": dict(cards), "raw_source": fact["source"],
            "shot_sum_reparse_error": diagnostic_error,
            "published_xg_comparison_only": [
                stats[k]["shot_xg"] - fact["xg"][s] for k, s in enumerate(("home", "away"))]}


def windows(targets, clean):
    index = defaultdict(list)
    for r in clean:
        for side, team in enumerate(r["teams"]):
            index[(r["league"], team)].append((r, side))
    output = []
    for target in targets:
        sides, deps = [], []
        for own in ("home_id", "away_id"):
            past = sorted([item for item in index[(target["league"], str(target[own]))]
                           if item[0]["date"] < target["date"]],
                          key=lambda item: (item[0]["date"], item[0]["id"]), reverse=True)[:10]
            weights = [(.25 if r["season"] != target["season"] else 1.) * math.exp(
                -(parse_time(target["date"] + "T00:00:00").date() -
                  parse_time(r["date"] + "T00:00:00").date()).days / 180)
                       for r, _ in past]
            total_weight = sum(weights)
            stats = {}
            for kind in ("shot_xg", "np_xg", "setpiece_xg", "eleven_np_xg", "tied_np_xg"):
                for suffix, opponent in (("f", False), ("a", True)):
                    stats[kind + "_" + suffix] = sum(
                        r["stats"][side ^ opponent][kind] * w
                        for (r, side), w in zip(past, weights)) / total_weight if total_weight else None
            stats["tied_fraction"] = sum(r["tied_regulation_minutes_proxy"] / 90 * w
                                         for (r, _), w in zip(past, weights)) / total_weight if total_weight else None
            stats["eleven_fraction"] = sum(r["eleven_regulation_minutes_proxy"] / 90 * w
                                           for (r, _), w in zip(past, weights)) / total_weight if total_weight else None
            stats["support"] = total_weight / (total_weight + 3)
            sides.append(stats)
            deps.append({"ids": [r["id"] for r, _ in past], "weights": weights,
                         "maximum_date": max((r["date"] for r, _ in past), default=None)})
        admitted = all(len(d["ids"]) >= 3 for d in deps)
        vals = {}
        if admitted:
            h, a = sides
            for key, field in (("np", "np_xg"), ("eleven", "eleven_np_xg"),
                               ("tied", "tied_np_xg"), ("setpiece", "setpiece_xg")):
                hf, ha, af, aa = [v + .25 for v in (h[field+"_f"], h[field+"_a"],
                                                   a[field+"_f"], a[field+"_a"])]
                xf, xa, yf, ya = [v + .25 for v in (h["shot_xg_f"], h["shot_xg_a"],
                                                   a["shot_xg_f"], a["shot_xg_a"])]
                vals[key+"_attack_edge"] = math.log(hf/af) - math.log(xf/yf)
                vals[key+"_defense_edge"] = math.log(aa/ha) - math.log(ya/xa)
                vals[key+"_total_ratio"] = math.log((hf+ha+af+aa)/(xf+xa+yf+ya))
            vals["tied_fraction"] = (h["tied_fraction"] + a["tied_fraction"]) / 2
            vals["eleven_fraction"] = (h["eleven_fraction"] + a["eleven_fraction"]) / 2
            vals["support"] = min(h["support"], a["support"])
        output.append({k: target[k] for k in ("id", "league", "season", "date", "goals", "label")} |
                      {"clean_admitted": admitted, "values": vals, "dependencies": deps})
    return output


def run(work, out, resume=False):
    out.mkdir(parents=True, exist_ok=True)
    source = work / "fotmob_full_history_2026-11-02"
    fact_path = source / "facts.json"
    facts = read(fact_path)
    clean, issues = [], []
    before = None
    queue = facts
    if resume:
        old_clean = read(out / "clean_facts.json")
        old_issues = read(out / "issues.json")
        before = read(out / "summary.json")
        joint_hashes = {name: hashlib.sha256((out/name).read_bytes()).hexdigest()
                        for name in ("clean_facts.json", "issues.json", "policy.json", "summary.json")}
        wanted = {r["id"] for r in old_issues}
        queue = [f for f in facts if "fotmob:" + f["native_event_id"] in wanted]
        clean = old_clean
        for row in clean:
            row.setdefault("own_goals_without_xg_excluded", [])
        dump(out / "first_pass_repair_record.json", {
            "original_summary": before, "original_artifact_hashes": joint_hashes,
            "original_issues": old_issues,
            "repair": "explicit_own_goal_no_xg_exclusion_and_unbounded_nonnegative_added_minutes",
            "long_added_time_evidence": {
                "fotmob:4513012": "Reims_Lille_2024_08_17_first_half_added34_and_shots_added33_35"}})
    dump(out / "policy.json", POLICY | {
        "facts_sha256": hashlib.sha256(fact_path.read_bytes()).hexdigest(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()})
    for i, fact in enumerate(queue):
        try:
            raw = gzip.decompress((source / fact["source"]["raw_file"]).read_bytes())
            if hashlib.sha256(raw).hexdigest() != fact["source"]["sha256"]:
                raise ValueError("raw_sha256_conflict")
            clean.append(extract(fact, raw))
        except (ValueError, TypeError, KeyError, FileNotFoundError) as exc:
            issues.append({"id": "fotmob:" + fact["native_event_id"], "league": fact["league"],
                           "season": fact["native_season"], "error": str(exc), "source": fact["source"]})
        if (i + 1) % 250 == 0:
            print("phase2 raw", i + 1, "accepted", len(clean), "rejected", len(issues), flush=True)
    targets = read(work / "fotmob_market_score_verified_2026-11-02/training_rows.json")
    rows = windows(targets, clean)
    clean_index = {r["id"]: r for r in clean}
    for row in rows:
        for d in row["dependencies"]:
            if any(clean_index[k]["date"] >= row["date"] or
                   clean_index[k]["league"] != row["league"] for k in d["ids"]):
                raise ValueError("clean_history_time_or_league_leakage")
    summary = {
        "raw_total": len(facts), "accepted": len(clean), "rejected": len(issues),
        "rejection_reasons": dict(Counter(r["error"] for r in issues)),
        "current_season": {"accepted": sum(r["season"] == "2026" for r in clean),
                           "red_card_matches": sum(r["season"] == "2026" and r["red_cards"] > 0 for r in clean),
                           "penalty_matches": sum(r["season"] == "2026" and r["penalty_shots"] > 0 for r in clean)},
        "target_rows": len(rows),
        "usable_windows": sum(r["clean_admitted"] for r in rows),
        "league_windows": {l: {"rows": sum(r["league"] == l for r in rows),
                               "usable": sum(r["league"] == l and r["clean_admitted"] for r in rows)}
                           for l in sorted({r["league"] for r in rows})},
        "ambiguous_shots_excluded": sum(r["ambiguous_shots"] for r in clean),
        "own_goal_shots_without_xg_excluded": sum(len(r["own_goals_without_xg_excluded"]) for r in clean),
        "initial_pass_rejections": before["rejected"] if before else None,
        "repaired_rows": len(queue)-len(issues) if resume else 0,
        "same_day_excluded": True, "production_activated": False,
    }
    dump(out / "clean_facts.json", clean)
    dump(out / "input_rows.json", rows)
    dump(out / "issues.json", issues)
    dump(out / "summary.json", summary)
    dump(out / "verification.json", {"status": "PASS", "raw_identity_hash_reparsed": len(clean),
                                    "rejected_retained": len(issues), "windows_checked": len(rows),
                                    "same_day_exclusion": True, "production_acceptance": False})
    (out / "report.md").write_text(
        "# 历史射门与比赛状态清洗\n\n"
        f"3950场原文逐条核验：合格{len(clean)}场，拒绝{len(issues)}场，原因保留。\n\n"
        f"257个预测目标中双方严格前日窗口可用{summary['usable_windows']}场。\n\n"
        "非点球xG取真实射门ExpectedGoals的子集，不替换同源公布球队总xG。"
        "进球及红牌同分钟的射门全部排除状态分类，以避免分钟精度的排序猜测。"
        "11对11与平局状态时长只用0至90分钟代理，未冒称含补时的精确比赛秒数；"
        "该时长只作支持/场景特征，未用于外推精确每90分钟xG。\n\n"
        "赛后射门与事件仅用于目标严格前日历史窗口；"
        "目标当场的红牌、点球、阵容和比分不进入自身输入。\n\n"
        "[来源及方法](policy.json)、[合格原文衍生事实](clean_facts.json)、"
        "[逐目标窗口](input_rows.json)、[拒绝记录](issues.json)、"
        "[覆盖统计](summary.json)、[核验](verification.json)。\n")
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    run(ROOT.parent, args.output.resolve(), args.resume)
