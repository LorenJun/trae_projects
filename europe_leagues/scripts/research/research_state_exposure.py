"""第138轮固定研究时钟下的比分状态机会强度；不拟合模型。"""
import copy
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_shots import normalize
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_uniform_gain import hashes_readback

WORK = ROOT.parent
CAPTURE = WORK/"change_direction_shots_2026-10-31"
FOLDER = WORK/"change_direction_round138_2026-11-01"
POLICY = {"round": 138, "clock": "integer_minutes_0_through_89",
    "goal_minutes": "entire_minute_excluded", "prior": "same_league_strict_prior_gap",
    "old_gap_days": 2, "current_gap_days": 1, "pseudo_exposure_minutes": 90,
    "tail": 16, "recent": 3, "extra_width": 64,
    "score_proof": "provider_unspecified", "untouched_holdout": False,
    "production_activation": False, "full_target_denominator": 258}


def eligible(q, r):
    return q["league"] == r["league"] and (
        date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= (
            2 if r["season"] == "2025" else 1)


def leaf(row, doc):
    doc, duplicates = normalize(doc)
    events = [(side, e) for side, key in enumerate(("h", "a")) for e in doc["shots"][key]]
    goals = [(int(e["minute"]), 1-s if e["result"] == "OwnGoal" else s)
        for s, e in events if e["result"] in ("Goal", "OwnGoal")]
    assert [sum(s == side for _, s in goals) for side in (0, 1)] == row["goals"]
    bad = set(m for m, _ in goals)
    scores = np.zeros((90, 2), dtype=int)
    for m, side in goals:
        if m < 89:
            scores[max(0, m+1):, side] += 1
    attempts = [[e for s, e in events if s == side and e["result"] != "OwnGoal"]
        for side in (0, 1)]
    complete = [bool(row["shot_statistics"][s][-1]) and all(
        e.get("xG") is not None for e in attempts[s]) for s in (0, 1)]
    sides = []
    for side in (0, 1):
        exposure = np.zeros(3, dtype=int)
        num = np.zeros((3, 4), dtype=float)
        for minute in range(90):
            if minute in bad:
                continue
            delta = scores[minute, side]-scores[minute, 1-side]
            state = 0 if delta == 0 else 1 if delta > 0 else 2
            exposure[state] += 1
            for event_side in (side, 1-side):
                es = [e for e in attempts[event_side] if int(e["minute"]) == minute]
                offset = 0 if event_side == side else 1
                num[state, 2+offset] += len(es)
                if complete[event_side]:
                    num[state, offset] += sum(float(e["xG"]) for e in es)
        den = np.repeat(exposure[:, None], 4, axis=1).astype(float)
        for j, s in enumerate((side, 1-side)):
            if not complete[s]:
                den[:, j] = 0
        sides.append({"exposure": exposure.tolist(), "numerator": num.tolist(),
            "denominator": den.tolist(), "both_xg_complete": all(complete)})
    return {"sides": sides, "xg_complete": complete, "duplicates": duplicates,
        "goal_minutes": sorted(bad), "full_event_goals": row["goals"],
        "outside_clock_attempts": [sum(not 0 <= int(e["minute"]) < 90 for e in shots)
            for shots in attempts]}


def prior(past, leaves):
    num, den = np.zeros((3, 4)), np.zeros((3, 4))
    for q in past:
        for side in leaves[q["id"]]["sides"]:
            num += np.asarray(side["numerator"])
            den += np.asarray(side["denominator"])
    rates = np.zeros((3, 4))
    flags = []
    for s in range(3):
        line = []
        for j in range(4):
            if den[s, j] > 0:
                rates[s, j] = 90*num[s, j]/den[s, j]
                line.append("state")
            elif den[:, j].sum() > 0:
                rates[s, j] = 90*num[:, j].sum()/den[:, j].sum()
                line.append("overall")
            else:
                rates[s, j] = 1.3 if j < 2 else 10.
                line.append("fixed")
        flags.append(line)
    return rates, {"ids": [q["id"] for q in past], "numerator": num.tolist(),
        "denominator": den.tolist(), "rates": rates.tolist(), "fallback": flags}


def level(tail, leaves, rates):
    num, den, exposure = np.zeros((3, 4)), np.zeros((3, 4)), np.zeros(3)
    complete = 0
    for q, s in tail:
        a = leaves[q["id"]]["sides"][s]
        num += a["numerator"]
        den += a["denominator"]
        exposure += a["exposure"]
        complete += a["both_xg_complete"]
    values = ((90*num+90*rates)/(den+90)).ravel().tolist()
    values += (exposure/max(1., exposure.sum())).tolist()
    values += [complete/max(1, len(tail))]
    return values, {"ids_roles": [[q["id"], s] for q, s in tail],
        "numerator": num.tolist(), "denominator": den.tolist(),
        "exposure": exposure.tolist(), "complete_matches": complete}


def feature(r, raw, leaves, cached_prior=None):
    past = [q for q in raw if eligible(q, r)]
    rates, pe = prior(past, leaves) if cached_prior is None else cached_prior
    states, evidence = [], []
    for side, team in enumerate((r["home_id"], r["away_id"])):
        tail = [(q, s) for q in past for s, t in enumerate((q["home_id"], q["away_id"]))
            if t == team][-16:]
        base, be = level(tail, leaves, rates)
        recent, re = level(tail[-3:], leaves, rates)
        venue, ve = level([(q, s) for q, s in tail if s == side], leaves, rates)
        states.append(base+[x-y for x, y in zip(recent, base)]+[
            x-y for x, y in zip(venue, base)])
        evidence.append({"base": be, "recent": re, "venue": ve})
    h, a = states
    extra = [x-y for x, y in zip(h, a)]+[(x+y)/2 for x, y in zip(h[:16], a[:16])]
    assert len(extra) == 64 and np.isfinite(extra).all()
    return extra, {"prior": pe, "teams": evidence}


def build(raw, existing, leaves):
    raw = sorted(raw, key=lambda q: (q["date"], q["id"]))
    cache, out = {}, []
    for i, r in enumerate(existing):
        key = r["league"], r["date"], r["season"]
        if key not in cache:
            cache[key] = prior([q for q in raw if eligible(q, r)], leaves)
        extra, evidence = feature(r, raw, leaves, cache[key])
        out.append({**r, "exposure_features": extra, "exposure_evidence": evidence})
        if (i+1) % 100 == 0:
            print("FEATURE138", i+1, len(existing), flush=True)
    return out


def sources():
    finalpath = WORK/"change_direction_round137_final_audit_2026-11-01.json"
    final = load(finalpath)
    assert final["status"] == "PASS_FINAL_READBACK"
    hashes = {**final["source_hashes"], str(finalpath): digest(finalpath)}
    source24 = WORK/"change_direction_round24_2026-10-31"
    hashes.update(load(source24/"source_hashes.json"))
    verification = WORK/"change_direction_round24_verification_2026-10-31.json"
    v = load(verification)
    assert v["status"] == "PASS" and v["independent_raw_leaves"] == 2156
    assert v["independent_scalar_feature_rows"] == 1867 and v["refits"] == 440
    for p in [verification, source24/"features.json", source24/"source_hashes.json",
            CAPTURE/"enriched_raw.json", CAPTURE/"capture_audit.json", Path(__file__),
            ROOT/"scripts/research/verify_state_exposure.py",
            WORK/"change_direction_round138_preregistration_2026-11-01.md"]:
        hashes[str(p)] = digest(p)
    audit = load(CAPTURE/"capture_audit.json")
    for q in load(CAPTURE/"enriched_raw.json"):
        p = CAPTURE/(q["id"].split(":")[-1]+".raw")
        assert digest(p) == audit["records"][q["id"]]["sha256"]
        hashes[str(p)] = digest(p)
    hashes_readback(hashes)
    return hashes


def prepare():
    synthetic = load(WORK/"change_direction_round138_synthetic_2026-11-01.json")
    assert synthetic["status"] == "PASS_SYNTHETIC_ONLY" and synthetic["no_real_model_fit"]
    hashes_readback(synthetic["source_hashes"])
    assert not FOLDER.exists() and FOLDER.parent.is_dir()
    hashes = sources()
    sp = WORK/"change_direction_round138_synthetic_2026-11-01.json"
    hashes[str(sp)] = digest(sp)
    raw = load(CAPTURE/"enriched_raw.json")
    old = load(WORK/"change_direction_round24_2026-10-31/features.json")
    assert len(raw) == 2156 and len(old) == 1867
    leaves = {q["id"]: leaf(q, load(CAPTURE/(q["id"].split(":")[-1]+".raw"))) for q in raw}
    out = build(raw, old, leaves)
    FOLDER.mkdir()
    for name, data in (("features", out), ("statistics", leaves),
            ("policy", POLICY), ("source_hashes", hashes)):
        save(FOLDER/(name+".json"), data)
    hashes_readback(hashes)
    print("PREPARED138", len(leaves), len(out), flush=True)


if __name__ == "__main__":
    prepare()
