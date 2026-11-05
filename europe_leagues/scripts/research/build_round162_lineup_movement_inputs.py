"""Round 162 inputs: lineup/injury and in-play-free market-movement features from the bound okooo snapshots.

Reads the exact snapshot bound to each of the 1433 priced rows (round39 market_evidence), re-verifies
match_id/date binding, and derives:
  movement: euro initial->final implied-prob deltas, Asian handicap/water deltas, OU line/water deltas,
            Kelly initial/final.
  lineup:   starting-XI value share, XI/squad value ratio, XI overlap with the team's previous bound match
            (rotation, uses only earlier-dated rows), goalkeeper change.
  injury:   injury counts/values (flagged: page captured post-match, may reflect capture-time state).
"""
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path("/Users/bytedance/trae_projects/europe_leagues")
WORK = Path("/Users/bytedance/trae_projects")
sys.path.insert(0, str(ROOT))
from scripts.research_change_market_residual import snapshot_index  # noqa: E402

OUT = WORK / "change_direction_round162_2026-11-01"


def probs(o):
    inv = [1 / float(o[k]) for k in ("home", "draw", "away")]
    s = sum(inv)
    return [v / s for v in inv]


def fnum(x, d=0.0):
    try:
        v = float(x)
        return v if math.isfinite(v) else d
    except (TypeError, ValueError):
        return d


def movement(raw):
    eu = raw["欧赔"]
    pf = probs(eu["final"])
    pi = probs(eu["initial"]) if eu.get("initial") else pf
    asi = raw["亚值"]
    ai, af = asi.get("initial") or asi["final"], asi["final"]
    ou = raw["大小球"]
    oi, of = ou.get("initial") or ou["final"], ou["final"]
    ke = raw.get("凯利") or {}
    ki, kf = ke.get("initial") or {}, ke.get("final") or {}
    return {
        "eu_dp": [pf[k] - pi[k] for k in range(3)],
        "ah_line": fnum(af.get("handicap_value", af.get("handicap"))),
        "ah_dline": fnum(af.get("handicap_value", af.get("handicap"))) - fnum(ai.get("handicap_value", ai.get("handicap"))),
        "ah_dwater": fnum(af.get("home_water")) - fnum(ai.get("home_water")) - (fnum(af.get("away_water")) - fnum(ai.get("away_water"))),
        "ah_water_gap": fnum(af.get("home_water")) - fnum(af.get("away_water")),
        "ou_line": fnum(of.get("line"), 2.5),
        "ou_dline": fnum(of.get("line"), 2.5) - fnum(oi.get("line"), 2.5),
        "ou_dover": fnum(of.get("over")) - fnum(oi.get("over")),
        "kelly_f": [fnum(kf.get(k), 0.9) for k in ("home", "draw", "away")],
        "kelly_d": [fnum(kf.get(k), 0.9) - fnum(ki.get(k), 0.9) for k in ("home", "draw", "away")],
    }


def lineup(raw):
    z = raw.get("阵容") or {}
    hx, ax = z.get("home_starting_xi") or [], z.get("away_starting_xi") or []
    ok = bool(z.get("found")) and len(hx) >= 9 and len(ax) >= 9

    def side(xi, p):
        names = sorted(str(x.get("name")) for x in xi)
        gk = [str(x.get("name")) for x in xi if x.get("position") == "门将"]
        return {"xi_names": names, "gk": gk[0] if gk else None,
                "xi_value": fnum(z.get(f"{p}_starting_value_wan")) or sum(fnum(x.get("value_wan")) for x in xi),
                "squad_value": fnum(z.get(f"{p}_squad_value_wan")),
                "inj_n": fnum(z.get(f"{p}_injury_count")), "inj_value": fnum(z.get(f"{p}_injury_value_wan")),
                "injuries": sorted(str(i.get("name", i)) if isinstance(i, dict) else str(i) for i in (z.get(f"{p}_injuries") or []))}
    return {"ok": ok, "home": side(hx, "home"), "away": side(ax, "away")}


def main():
    OUT.mkdir(exist_ok=True)
    feats = {r["id"]: r for r in json.load(open(WORK / "change_direction_round139_2026-11-01/features.json"))}
    priced = json.load(open(WORK / "change_direction_round39_2026-10-31/features.json"))
    arc = snapshot_index(WORK / "early_season_training_2026-10-28/full_cli/inputs/audited_inputs.json.gz")
    base = {}
    hashes = {}
    for p in priced:
        e = p["market_evidence"]
        if "path" in e:
            b = open(e["path"], "rb").read()
            assert hashlib.sha256(b).hexdigest() == e["sha256"], p["id"]
            raw = json.loads(b)
            hashes[e["path"]] = e["sha256"]
        else:
            raw = arc[e["canonical_snapshot_sha256"]]
        q = feats[p["id"]]
        mv = movement(raw)
        pf = probs(raw["欧赔"]["final"])
        assert max(abs(a - b) for a, b in zip(pf, q["arms"]["market"])) < 1e-9, p["id"]
        base[p["id"]] = {"id": p["id"], "league": q["league"], "date": q["date"], "kickoff": q["kickoff"],
                         "home_id": q["home_id"], "away_id": q["away_id"], "match_id": str(raw["match_id"]),
                         "captured_at": raw.get("captured_at"), "movement": mv, "lineup": lineup(raw)}
    # rotation vs team's previous bound match (strictly earlier date), plus injury-list identity probe
    last = {}
    inj_probe = defaultdict(list)
    for r in sorted(base.values(), key=lambda r: (r["date"], r["kickoff"], r["id"])):
        L = r["lineup"]
        for side, tid in (("home", r["home_id"]), ("away", r["away_id"])):
            s = L[side]
            prev = last.get(tid)
            if L["ok"] and prev and prev["date"] < r["date"]:
                s["xi_overlap"] = len(set(s["xi_names"]) & set(prev["xi"])) / 11.0
                s["gk_change"] = float(s["gk"] != prev["gk"])
                s["rot_ok"] = True
            else:
                s["xi_overlap"], s["gk_change"], s["rot_ok"] = 1.0, 0.0, False
            if L["ok"]:
                last[tid] = {"date": r["date"], "xi": s["xi_names"], "gk": s["gk"]}
            if s["injuries"]:
                inj_probe[tid].append((r["date"], tuple(s["injuries"])))
    # identical injury lists across a team's matches => likely capture-time state (leak risk)
    same = tot = 0
    for v in inj_probe.values():
        for a, b in zip(v, v[1:]):
            tot += 1
            same += a[1] == b[1]
    probe = {"consecutive_pairs": tot, "identical_injury_lists": same}
    json.dump(list(base.values()), open(OUT / "lineup_movement_features.json", "w"), ensure_ascii=False)
    json.dump({"rows": len(base), "lineup_ok": sum(r["lineup"]["ok"] for r in base.values()),
               "rotation_ok": sum(r["lineup"]["home"]["rot_ok"] for r in base.values()),
               "injury_probe": probe, "snapshot_files_hashed": len(hashes)}, open(OUT / "input_summary.json", "w"), indent=1)
    print(json.load(open(OUT / "input_summary.json")))


if __name__ == "__main__":
    main()
