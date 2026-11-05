"""第138轮独立事件时间段、标量强度与历史窗口复算；拟合前执行。"""
import argparse
import copy
from datetime import date, datetime
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import (
    WORK, CAPTURE, FOLDER, leaf, feature, build, hashes_readback)


def independent_normalize(doc):
    doc = copy.deepcopy(doc)
    counts = {}
    for key in ("h", "a"):
        roster = list(doc["rosters"][key].values())
        player_ids = {}
        fields = ("player_id", "team_id", "h_a", "time", "goals", "own_goals", "shots", "xG")
        for p in roster:
            value = tuple(p[k] for k in fields)
            pid = str(p["player_id"])
            assert pid not in player_ids or player_ids[pid][0] == value
            player_ids[pid] = value, p
        duplicate = len(roster)-len(player_ids)
        es = []
        for e in doc["shots"][key]:
            consumed = {k: v for k, v in e.items() if k != "id"}
            if not duplicate or not any(consumed == {
                    k: v for k, v in a.items() if k != "id"} for a in es):
                es.append(e)
        counts[key] = {"duplicate_player_rows": duplicate,
            "duplicate_shot_rows": len(doc["shots"][key])-len(es)}
        doc["shots"][key] = es
        doc["rosters"][key] = {str(p["id"]): p for _, p in player_ids.values()}
    return doc, counts


def scalar_leaf(row, document, bind=True):
    doc, duplicates = independent_normalize(document)
    events = [(s, e) for s, key in enumerate(("h", "a")) for e in doc["shots"][key]]
    goals = []
    ids = []
    for s, e in events:
        minute = int(e["minute"])
        assert float(e["minute"]) == minute and minute >= 0
        if e["result"] in ("Goal", "OwnGoal"):
            goals.append((minute, s if e["result"] == "Goal" else 1-s))
        if bind:
            key = ("h", "a")[s]
            roster = list(doc["rosters"][key].values())
            assert all(str(p["team_id"]) == (row["home_id"], row["away_id"])[s]
                and p["h_a"] == key for p in roster)
            assert str(e["match_id"]) == row["id"].split(":")[-1]
            assert str(e["season"]) == row["season"] and e["h_a"] == key
            assert datetime.fromisoformat(e["date"]) == datetime.fromisoformat(
                row["kickoff"]).replace(tzinfo=None)
            assert [int(e["h_goals"]), int(e["a_goals"])] == row["goals"]
            assert str(e["player_id"]) in {str(p["player_id"]) for p in roster}
            assert str(e["h_team"]) == row["home"] and str(e["a_team"]) == row["away"]
            ids.append(str(e["id"]))
    assert len(ids) == len(set(ids))
    totals = [sum(team == s for _, team in goals) for s in (0, 1)]
    assert totals == row["goals"]
    attempts = [[e for s, e in events if s == side and e["result"] != "OwnGoal"]
        for side in (0, 1)]
    complete = []
    for s in (0, 1):
        known = [float(e["xG"]) for e in attempts[s] if e.get("xG") is not None]
        assert all(math.isfinite(x) and 0 <= x <= 1 for x in known)
        available = len(known) == len(attempts[s]) and not (
            row["xg"][s] > .0001 and math.fsum(known) == 0)
        assert available == bool(row["shot_statistics"][s][-1])
        complete.append(available)
        if bind:
            roster = list(doc["rosters"][("h", "a")[s]].values())
            assert sum(int(p["shots"]) for p in roster) == len(attempts[s])
            assert abs(math.fsum(known)-math.fsum(float(p["xG"]) for p in roster)) < .0001
    bad = {m for m, _ in goals}
    sides = []
    for side in (0, 1):
        # Independently form constant-score intervals delimited by goal minutes.
        exposure = [0]*3
        numerator = [[0.]*4 for _ in range(3)]
        boundaries = sorted({0, 90, *[m for m in bad if 0 <= m < 90],
            *[m+1 for m in bad if 0 <= m < 90]})
        for lo, hi in zip(boundaries, boundaries[1:]):
            if lo in bad:
                assert hi == lo+1
                continue
            delta = sum((1 if team == side else -1) for m, team in goals if m < lo)
            state = 0 if delta == 0 else 1 if delta > 0 else 2
            exposure[state] += hi-lo
            for j, shooter in enumerate((side, 1-side)):
                es = [e for e in attempts[shooter] if lo <= int(e["minute"]) < hi]
                numerator[state][j+2] += len(es)
                if complete[shooter]:
                    numerator[state][j] += math.fsum(float(e["xG"]) for e in es)
        denominator = [[float(n) if j >= 2 or complete[(side, 1-side)[j]]
            else 0. for j in range(4)] for n in exposure]
        assert sum(exposure) == 90-len([m for m in bad if m < 90])
        sides.append({"exposure": exposure, "numerator": numerator,
            "denominator": denominator, "both_xg_complete": all(complete)})
    return {"sides": sides, "xg_complete": complete, "duplicates": duplicates,
        "goal_minutes": sorted(bad), "full_event_goals": totals,
        "outside_clock_attempts": [sum(int(e["minute"]) >= 90 for e in es) for es in attempts]}


def scalar_feature(row, raw, stats):
    gap = 2 if row["season"] == "2025" else 1
    limit = date.fromisoformat(row["date"]).toordinal()-gap
    past = sorted([q for q in raw if q["league"] == row["league"] and
        date.fromisoformat(q["date"]).toordinal() <= limit], key=lambda q: (q["date"], q["id"]))
    numbers, denominators, rates, flags = [], [], [], []
    for state in range(3):
        ns, ds, rs, fs = [], [], [], []
        for j in range(4):
            n = math.fsum(stats[q["id"]]["sides"][s]["numerator"][state][j]
                for q in past for s in (0, 1))
            d = math.fsum(stats[q["id"]]["sides"][s]["denominator"][state][j]
                for q in past for s in (0, 1))
            ns.append(n)
            ds.append(d)
            if d:
                rs.append(90*n/d)
                fs.append("state")
            else:
                nn = math.fsum(stats[q["id"]]["sides"][s]["numerator"][k][j]
                    for q in past for s in (0, 1) for k in range(3))
                dd = math.fsum(stats[q["id"]]["sides"][s]["denominator"][k][j]
                    for q in past for s in (0, 1) for k in range(3))
                rs.append(90*nn/dd if dd else 1.3 if j < 2 else 10.)
                fs.append("overall" if dd else "fixed")
        numbers.append(ns)
        denominators.append(ds)
        rates.append(rs)
        flags.append(fs)
    pe = {"ids": [q["id"] for q in past], "numerator": numbers,
        "denominator": denominators, "rates": rates, "fallback": flags}
    def window(tail):
        ns, ds, exposure = [], [], []
        values = []
        for k in range(3):
            ns.append([math.fsum(stats[q["id"]]["sides"][s]["numerator"][k][j]
                for q, s in tail) for j in range(4)])
            ds.append([math.fsum(stats[q["id"]]["sides"][s]["denominator"][k][j]
                for q, s in tail) for j in range(4)])
            exposure.append(sum(stats[q["id"]]["sides"][s]["exposure"][k] for q, s in tail))
            values.extend(90*(ns[k][j]+rates[k][j])/(ds[k][j]+90) for j in range(4))
        complete = sum(stats[q["id"]]["sides"][s]["both_xg_complete"] for q, s in tail)
        values.extend(e/max(1, sum(exposure)) for e in exposure)
        values.append(complete/max(1, len(tail)))
        return values, {"ids_roles": [[q["id"], s] for q, s in tail], "numerator": ns,
            "denominator": ds, "exposure": exposure, "complete_matches": complete}
    vectors, evidence = [], []
    for side, team in enumerate((row["home_id"], row["away_id"])):
        tail = []
        for q in past:
            for s in (0, 1):
                if (q["home_id"], q["away_id"])[s] == team:
                    tail.append((q, s))
        tail = tail[-16:]
        b, be = window(tail)
        r, re = window(tail[-3:])
        v, ve = window([(q, s) for q, s in tail if s == side])
        vectors.append(b+[r[j]-b[j] for j in range(16)]+[v[j]-b[j] for j in range(16)])
        evidence.append({"base": be, "recent": re, "venue": ve})
    return [vectors[0][j]-vectors[1][j] for j in range(48)]+[
        (vectors[0][j]+vectors[1][j])/2 for j in range(16)], {"prior": pe, "teams": evidence}


def equal(a, b):
    if isinstance(a, dict):
        assert a.keys() == b.keys()
        for k in a:
            equal(a[k], b[k])
    elif isinstance(a, (list, tuple)):
        assert len(a) == len(b)
        for x, y in zip(a, b):
            equal(x, y)
    elif isinstance(a, (float, int)) and not isinstance(a, bool):
        assert abs(a-b) < 1e-9, (a, b)
    else:
        assert a == b, (a, b)


def synthetic():
    def fixture(events, available=(True, True)):
        doc = {"rosters": {"h": {}, "a": {}}, "shots": {"h": [], "a": []}}
        goals = [0, 0]
        for side, minute, result, xg in events:
            doc["shots"][("h", "a")[side]].append({
                "id": str(sum(map(len, doc["shots"].values()))), "minute": str(minute),
                "result": result, "xG": xg})
            if result in ("Goal", "OwnGoal"):
                goals[1-side if result == "OwnGoal" else side] += 1
        row = {"id": "test", "league": "test", "season": "2026", "date": "2026-01-01",
            "home_id": "1", "away_id": "2", "goals": goals,
            "xg": [.5 if available[s] else 1. for s in (0, 1)],
            "shot_statistics": [[float(a)] for a in available]}
        # Finite zero xG availability must match native missing convention.
        for s in (0, 1):
            if not doc["shots"][("h", "a")[s]]:
                row["xg"][s] = 0.
        return row, doc
    cases = [
        [(0, 10, "Goal", .2), (1, 10, "SavedShot", .3), (0, 11, "SavedShot", .1),
            (1, 30, "Goal", .4), (1, 31, "SavedShot", .2), (0, 95, "Goal", .1)],
        [(0, 0, "OwnGoal", 0.), (0, 1, "SavedShot", .2), (1, 89, "Goal", .1)],
        [(0, 40, "SavedShot", .1), (1, 50, "SavedShot", .2)],
        [(0, m, "Goal", .1) for m in range(90)]+[(1, 100, "SavedShot", .2)],
        [(0, 10, "Goal", 0.), (0, 11, "SavedShot", None), (1, 12, "SavedShot", .2)]]
    data, stats = [], {}
    for i, events in enumerate(cases):
        row, doc = fixture(events, (False, True) if i == 4 else (True, True))
        equal(leaf(row, doc), scalar_leaf(row, doc, bind=False))
        if i == 0:
            assert leaf(row, doc)["sides"][0]["exposure"] == [69, 19, 0]
        row["id"] = "fixture"+str(i)
        row["date"] = "2025-12-"+str(20+i)
        data.append(row)
        stats[row["id"]] = leaf(row, doc)
    target = {**data[0], "id": "target", "date": "2026-01-01"}
    data.sort(key=lambda q: (q["date"], q["id"]))
    equal(feature(target, data, stats), scalar_feature(target, data, stats))
    changed = copy.deepcopy(target)
    changed.update(goals=[999, 888], label=-999, xg=[999., 999.],
        process_statistics=[[999.]*8]*2, future_results=[999])
    equal(feature(target, data, stats), feature(changed, data, stats))
    polluted = data+[dict(target), {**target, "id": "future", "date": "2026-01-02"},
        {**target, "id": "other_league", "league": "other", "date": "2025-12-01"}]
    # Excluded rows have no leaf at all; any read would fail.
    equal(feature(target, data, stats), feature(target, polluted, stats))
    equal(feature(target, [], {}), scalar_feature(target, [], {}))
    assert all(a == "fixed" for line in feature(target, [], {})[1]["prior"]["fallback"] for a in line)
    old = {**target, "season": "2025"}
    yesterday = {**target, "id": "yesterday", "date": "2025-12-31"}
    equal(feature(old, data, stats), feature(old, data+[yesterday], stats))
    paths = [Path(__file__), ROOT/"scripts/research/research_state_exposure.py"]
    receipt = {"status": "PASS_SYNTHETIC_ONLY", "no_real_model_fit": True,
        "timeline_cases": 5, "pollution_and_fallback_checks": 5,
        "source_hashes": {str(p): digest(p) for p in paths}}
    out = WORK/"change_direction_round138_synthetic_2026-11-01.json"
    assert not out.exists()
    save(out, receipt)
    print(receipt, flush=True)


def verify():
    hashes = load(FOLDER/"source_hashes.json")
    hashes_readback(hashes)
    raw, old, current, saved = [load(p) for p in (CAPTURE/"enriched_raw.json",
        WORK/"change_direction_round24_2026-10-31/features.json",
        FOLDER/"features.json", FOLDER/"statistics.json")]
    stats = {}
    for i, q in enumerate(raw):
        stats[q["id"]] = scalar_leaf(q, load(CAPTURE/(q["id"].split(":")[-1]+".raw")))
        equal(stats[q["id"]], saved[q["id"]])
        if (i+1) % 200 == 0:
            print("LEAF138_SCALAR", i+1, len(raw), flush=True)
    assert len(stats) == 2156 and len(current) == len(old) == 1867
    oi = {r["id"]: r for r in old}
    parent = load(WORK/"change_direction_round137_2026-10-31/predictions.json")
    target_ids = {r["id"] for r in parent}
    assert len(target_ids) == 258 and target_ids <= set(oi)
    pollution = 0
    for i, r in enumerate(current):
        for k, value in oi[r["id"]].items():
            assert r[k] == value
        values, evidence = scalar_feature(r, raw, stats)
        equal(values, r["exposure_features"])
        equal(evidence, r["exposure_evidence"])
        if r["id"] in target_ids:
            poisoned = copy.deepcopy(r)
            poisoned.update(goals=[999, 999], xg=[888., 888.], label=-99,
                process_statistics=[[777.]*8]*2, shot_statistics=[[666.]*13]*2)
            ordered = sorted(raw, key=lambda q: (q["date"], q["id"]))
            equal(feature(poisoned, ordered, saved)[0], values)
            pollution += 1
        if (i+1) % 100 == 0:
            print("FEATURE138_SCALAR", i+1, len(current), flush=True)
    hashes_readback(hashes)
    for p in (FOLDER/"features.json", FOLDER/"statistics.json", FOLDER/"policy.json",
            FOLDER/"source_hashes.json"):
        hashes[str(p)] = digest(p)
    receipt = {"status": "PASS_PREFIT_INDEPENDENT", "no_real_model_fit": True,
        "raw_leaves": 2156, "feature_rows": 1867, "extra_width": 64,
        "target_pollution_checks": pollution, "full_target_denominator": 258,
        "missing_xg_sides": [[q["id"], s] for q in raw for s in (0, 1)
            if not stats[q["id"]]["xg_complete"][s]],
        "source_hashes": hashes}
    path = WORK/"change_direction_round138_feature_verification_2026-11-01.json"
    assert not path.exists()
    save(path, receipt)
    print("PREFIT138_PASS", len(hashes), pollution, receipt["missing_xg_sides"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--synthetic", action="store_true")
    a = p.parse_args()
    synthetic() if a.synthetic else verify()
