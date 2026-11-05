"""Independent raw hashes, scalar probability metrics and explicit state-window readback."""
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import brentq
from scipy.stats import binomtest

OUT = Path(__file__).resolve().parent
WORK = OUT.parent
sys.path.insert(0, str(WORK/"europe_leagues"))
from domain.fotmob_history import match
from domain.prediction_evidence import parse_time


def read(p):
    return json.loads(p.read_text())


def dump(name, value):
    (OUT/name).write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                    allow_nan=False)+"\n")


def probability(odds):
    inverse = np.array([1/float(odds[k]) for k in ("home", "draw", "away")])
    exponent = brentq(lambda x: math.fsum(inverse**x)-1, .001, 100, xtol=1e-14)
    return (inverse**exponent).tolist()


def top(p):
    return max(range(3), key=p.__getitem__)


def run():
    rows = read(OUT/"matches.json")
    registration = read(OUT/"registration.json")
    for name, expected in registration["sources"].items():
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == expected
    facts = read(WORK/"fotmob_full_history_2026-11-02/facts.json")
    lookup = {"fotmob:"+f["native_event_id"]: f for f in facts}
    dependencies = {r["id"] for r in rows}
    dependencies.update(g["id"] for r in rows for g in r["state"]["h2h"]["matches"])
    dependencies.update(g for r in rows for side in ("home", "away") for g in r["state"][side]["recent_ids"])
    raw_count, parsed_count = 0, 0
    for f in facts:
        raw = gzip.decompress((WORK/"fotmob_full_history_2026-11-02"/f["source"]["raw_file"]).read_bytes())
        assert len(raw) == f["source"]["bytes"]
        assert hashlib.sha256(raw).hexdigest() == f["source"]["sha256"]
        raw_count += 1
        if "fotmob:"+f["native_event_id"] in dependencies:
            parsed = match(raw, {k: f[k] for k in (
                "provider", "native_event_id", "league", "native_competition",
                "native_season", "teams", "kickoff", "status", "score", "url")})
            assert all(parsed[k] == f[k] for k in parsed)
            parsed_count += 1
    maximum_probability_error = 0
    for r in rows:
        for phase in ("initial", "final"):
            p = probability(r["market"][phase+"_odds"])
            maximum_probability_error = max(maximum_probability_error,
                max(abs(a-b) for a, b in zip(p, r[phase+"_probability"])))
        assert r["market"]["capture_before_kickoff"] == (
            parse_time(r["market"]["captured_at"]) < parse_time(r["kickoff"]))
        for side, team_key in (("home", "home"), ("away", "away")):
            tid = r["state"][side]["team_id"]
            target = lookup[r["id"]]
            prior = [f for f in facts if f["league"] == r["league"]
                     and f["native_season"] == target["native_season"]
                     and parse_time(f["kickoff"]).astimezone(parse_time(r["date"]+"T00:00:00").tzinfo).date().isoformat() < r["date"]
                     and tid in (f["teams"]["home"]["team_id"], f["teams"]["away"]["team_id"])]
            prior.sort(key=lambda f: (f["kickoff"], "fotmob:"+f["native_event_id"]))
            assert ["fotmob:"+f["native_event_id"] for f in prior[-5:]] == r["state"][side]["recent_ids"]
            gf, ga, xf, xa = [], [], [], []
            for f in prior[-5:]:
                own = "home" if f["teams"]["home"]["team_id"] == tid else "away"
                other = "away" if own == "home" else "home"
                gf.append(f["score"][own]); ga.append(f["score"][other])
                xf.append(f["xg"][own]); xa.append(f["xg"][other])
            for key, values in (("gf", gf), ("ga", ga), ("xgf", xf), ("xga", xa)):
                assert abs(sum(values)/len(values)-r["state"][side][key]) < 1e-12
    assert maximum_probability_error < 1e-10
    switches = [r for r in rows if top(r["initial_probability"]) != top(r["final_probability"])]
    lost = [r for r in switches if top(r["initial_probability"]) == r["label"]]
    new = [r for r in switches if top(r["final_probability"]) == r["label"]]
    paired_common = []
    for r in rows:
        companies = r["market"]["paired_euro"]
        if not companies:
            continue
        pi = [sum(c["initial"][k] for c in companies)/len(companies) for k in range(3)]
        pf = [sum(c["final"][k] for c in companies)/len(companies) for k in range(3)]
        paired_common.append({"id": r["id"], "initial": pi, "final": pf, "label": r["label"]})
    bins = {}
    for name, subset in (
        ("switches", switches), ("stable", [r for r in rows if r not in switches]),
        ("h2h_at_least2_draws", [r for r in rows if r["state"]["h2h"]["draws"] >= 2])):
        bins[name] = {"n": len(subset), "baseline_hits": sum(r["correct"] for r in subset),
                      "true_draws": sum(r["label"] == 1 for r in subset),
                      "mean_baseline_confidence": sum(max(r["baseline_probability"]) for r in subset)/len(subset)}
    extra = {
        "initial_final_mcnemar_exact_two_sided": float(binomtest(len(new), len(lost)+len(new), .5).pvalue),
        "switches": [{k: r[k] for k in (
            "id", "match_id", "event", "date", "goals", "initial_probability",
            "final_probability", "baseline_probability")} for r in switches],
        "switch_max_final_confidence": max(max(r["final_probability"]) for r in switches),
        "switches_common_company_direction_agrees": sum(
            top(next(p for p in paired_common if p["id"] == r["id"])["initial"]) == top(r["initial_probability"])
            and top(next(p for p in paired_common if p["id"] == r["id"])["final"]) == top(r["final_probability"])
            for r in switches),
        "common_company_cohort": {"n": len(paired_common),
            "initial_hits": sum(top(p["initial"]) == p["label"] for p in paired_common),
            "final_hits": sum(top(p["final"]) == p["label"] for p in paired_common)},
        "groups": bins,
        "previous_window_below3_sides": sum(len(r["state"][s]["previous_ids"]) < 3 for r in rows for s in ("home", "away")),
        "flag_coverage": {flag: {"wrong": sum(not r["correct"] and r["flags"][flag] for r in rows),
                                "correct": sum(r["correct"] and r["flags"][flag] for r in rows)}
                          for flag in rows[0]["flags"]},
    }
    dump("supplemental_diagnostics.json", extra)
    base = read(OUT/"verification.json")
    verification = {**base, "independent_raw_file_hash_checks": raw_count,
        "raw_match_reparsed_targets_recent_h2h": parsed_count,
        "independent_scipy_power_max_probability_error": maximum_probability_error,
        "independent_recent_windows": len(rows)*2,
        "note": "raw reparsing uses the existing native adapter; devig solver and state-window metrics independently calculated"}
    dump("verification.json", verification)
    files = [p for p in OUT.iterdir() if p.is_file() and p.name != "manifest.json"]
    dump("manifest.json", {"files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}})
    print(json.dumps({"verification": verification, "additional": {
        k: v for k, v in extra.items() if k not in ("switches", "flag_coverage")}}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run()
