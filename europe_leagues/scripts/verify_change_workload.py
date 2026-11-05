"""独立赛程计数、原文散列、同日排除与第42轮完整重拟合。"""
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import sys
import math

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.verify_change_joint_markets import read, verify_round
from scripts.research_change_joint_markets import fit_predict
from scripts.research_change_workload import LEAGUES, ALIASES


def scalar_vector(raws, team, row):
    bj = timezone(timedelta(hours=8))
    dt = datetime.fromisoformat(row["kickoff"])
    dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    cutoff = datetime.fromisoformat(row["date"]).date()-timedelta(
        days=1 if row["season"] == "2025" else 0)
    events = {}
    for data in raws:
        assert str(data["team"]["id"]) == team
        for event in data["events"]:
            competition = event["competitions"][0]
            state = competition["status"]
            slug = event["league"]["slug"]
            if state["type"].get("completed") is not True or "friendly" in slug:
                continue
            kickoff = datetime.fromisoformat(event["date"].replace("Z", "+00:00"))
            age = (dt-kickoff).total_seconds()/86400
            if kickoff.astimezone(bj).date() >= cutoff or not 0 < age <= 28:
                continue
            me = next(x for x in competition["competitors"] if str(x["team"]["id"]) == team)
            events[str(event["id"])] = (kickoff, age, slug,
                int(me["homeAway"] == "away"), int(state.get("clock", 0) > 6000))
    values = sorted(events.values())
    deps = sorted(events)
    if not values:
        return [math.nan]*13, deps
    ages = [x[1] for x in values]
    counts = [sum(lo < a <= hi for a in ages) for lo, hi in ((0, 7), (7, 14), (0, 14), (14, 28))]
    v = [min(ages[-1], 21)/7]+counts
    v.extend([sum(x[1] <= 7 and x[2] != LEAGUES[row["league"]] for x in values),
              sum(x[1] <= 14 and x[2].startswith("uefa.") for x in values),
              sum(x[1] <= 7 and x[2].startswith("uefa.") and x[3] for x in values),
              sum(x[1] <= 14 and x[4] for x in values),
              sum(x[1] <= 7 and x[3] for x in values),
              counts[0]-counts[1], counts[2]-counts[3],
              sum(math.exp(-a/7) for a in ages)])
    return v, deps


def run(root, output, round_number):
    cap = root/"change_direction_workload_capture_2026-10-31"
    result_dir = root/f"change_direction_round{round_number}_2026-10-31"
    design = read(result_dir/"policy.json")["design"]
    features = read(result_dir/"features.json")
    original = {r["id"]: r for r in read(root/"change_direction_round32_2026-10-31/features.json")}
    mapping = read(cap/"mapping.json")
    assert len(mapping) == 107 and not read(cap/"failures.json")
    for receipt in read(cap/"receipts.json"):
        assert hashlib.sha256(Path(receipt["path"]).read_bytes()).hexdigest() == receipt["sha256"]
    lookup = {(t["league"], t["native_id"]): t for t in mapping}
    raws = {t["espn_id"]: [read(cap/f"schedule_{t['espn_id']}_{year}.json")
                           for year in (2025, 2026)] for t in mapping}
    dependencies = {r["id"]: r for r in read(result_dir/"dependencies.json")}
    checks = 0
    for row in features:
        values = []
        for j, side in enumerate(("home", "away")):
            t = lookup[(row["league"], str(row[side+"_id"]))]
            assert t["native_name"] == row[side]
            expected_name = ALIASES.get(row[side], row[side])
            assert expected_name == t["espn_name"] or t["mapping_basis"] == "exact_provider_name_with_league"
            v, deps = scalar_vector(raws[t["espn_id"]], t["espn_id"], row)
            assert deps == sorted(dependencies[row["id"]]["events"][j])
            values.append(np.array(v))
            checks += 1
        v = np.r_[values[0], values[1], values[0]-values[1], values[0]+values[1]]
        np.testing.assert_allclose(v, row["workload_features"], equal_nan=True, atol=1e-12)
        extra = v.tolist()
        if design == "compact":
            h, a, diff, total = [v[i:i+13] for i in (0, 13, 26, 39)]
            base = original[row["id"]]
            gap = base["market_features"][0]-base["market_features"][2]
            c = base["change_features"]
            extra = [diff[i] for i in (0, 1, 2, 5, 6, 7, 10, 11)]
            extra += [total[i] for i in (0, 1, 2, 5, 6, 7, 10, 11)]
            extra += [h[i] for i in (0, 1, 6, 7)]+[a[i] for i in (0, 1, 6, 7)]
            extra += [diff[0]*gap, diff[1]*gap, diff[7]*gap,
                      total[1]*c[51], diff[0]*c[50], total[7]*abs(gap)]
        np.testing.assert_allclose(original[row["id"]]["market_features"]+extra,
                                   row["market_features"], equal_nan=True, atol=1e-12)
    # Inject a completed future/same-day cup and ensure history extraction is unchanged.
    for league in LEAGUES:
        row = next(r for r in features if r["league"] == league and r["season"] == "2026")
        t = lookup[(league, str(row["home_id"]))]
        team = t["espn_id"]
        old = raws[team]
        altered = json.loads(json.dumps(old))
        noon = datetime.fromisoformat(row["date"]).replace(tzinfo=timezone(timedelta(hours=8)), hour=12)
        for delta in (0, 2):
            altered[0]["events"].append({"id": "future_"+str(delta),
                "date": (noon+timedelta(days=delta)).isoformat(), "league": {"slug": "uefa.champions"},
                "competitions": [{"status": {"type": {"completed": True}, "clock": 7200},
                    "competitors": [{"team": {"id": team}, "homeAway": "away"}]}]})
        base, bdeps = scalar_vector(old, team, row)
        changed, cdeps = scalar_vector(altered, team, row)
        np.testing.assert_allclose(base, changed, equal_nan=True, atol=1e-12)
        assert bdeps == cdeps
    result = {"status": "PASS", "independent_team_windows": checks, "raw_schedule_count": 214,
        "same_day_future_schedule_pollution_leagues": list(LEAGUES),
        f"round{round_number}": verify_round(result_dir, fit_predict),
        "scope": "postmatch_refetch_research",
        "note": "Schedule arithmetic is independent; complete refits reuse fitting function.",
        "verification_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--round", type=int, default=42)
    a = p.parse_args()
    run(Path(a.root).resolve(), Path(a.output).resolve(), a.round)
