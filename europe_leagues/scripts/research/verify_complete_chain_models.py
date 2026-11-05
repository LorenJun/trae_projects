"""Probe actual full-chain components against target outcome contamination."""
import argparse
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research.research_complete_chain_oof import (
    load, save, native, shot_compact, graph, opportunity, prepare, spectral,
    advantage, offset_fit_predict, digest)


def verify(work):
    out = work/"complete_chain_oof_2026-11-01"
    rows = load(out/"oof.json")
    native_rows, raw = load(out/"native_features.json"), load(out/"raw.json")
    ni = {r["id"]: r for r in native_rows}
    checks = []
    for league in sorted({r["league"] for r in rows}):
        candidates = sorted([r for r in rows if r["league"] == league and
                             r["reference_target"] and r["eligible"]],
                            key=lambda r: (r["date"], r["id"]))
        assert candidates
        target = candidates[0]
        day = target["date"]
        training = [r for r in native_rows if r["league"] == league and r["date"] < day]
        ts = [ni[target["id"]]]
        changed = copy.deepcopy(ts)
        changed[0].update(label=2, goals=[90, 80], xg=[50., 60.],
                          process_statistics=[[99.]*8]*2)
        for scope in ("style", "shots", "roster"):
            def adapt(rs):
                if scope == "style":
                    return rs
                return [{**r, "style_features": r["shot_features"] if scope == "shots"
                         else r["style_features"]+r["roster_features"]} for r in rs]
            spec = ("boost", 15., .25) if scope == "shots" else ("linear", .03, .25)
            left = native(adapt(training), adapt(ts), spec)
            right = native(adapt(training), adapt(changed), spec)
            np.testing.assert_array_equal(left, right)
            checks.append([league, scope, target["id"]])
        np.testing.assert_array_equal(shot_compact(training, ts, ("linear", .003)),
                                      shot_compact(training, changed, ("linear", .003)))
        gp = [r for r in raw if r["league"] == league and r["date"] < day]
        np.testing.assert_array_equal(graph(gp, ts, day, (180., .5, .015))[0],
                                      graph(gp, changed, day, (180., .5, .015))[0])
        checks += [[league, "compact", target["id"]], [league, "graph", target["id"]]]
        priced = [r for r in rows if r["league"] == league and r["date"] < day]
        previous = [r for r in priced if r["eligible"]]
        t = copy.deepcopy([target])
        polluted = copy.deepcopy(t)
        polluted[0].update(label=2, goals=[90, 80], xg=[50., 60.],
                           process_statistics=[[99.]*8]*2)
        np.testing.assert_array_equal(offset_fit_predict(priced, t, 1., "draw"),
                                      offset_fit_predict(priced, polluted, 1., "draw"))
        pp = [{**r, "probs": {"round13_best": r["arms"]["style"],
              **{n: r["arms"][n] for n in ("shots", "roster", "compact", "graph")}}} for r in previous]
        for r in t+polluted:
            r["probs"] = {"round13_best": r["arms"]["style"],
                         **{n: r["arms"][n] for n in ("shots", "roster", "compact", "graph")}}
        np.testing.assert_array_equal(opportunity(pp, t, 3.), opportunity(pp, polluted, 3.))
        for name, df in (("spectral_df10", 10.), ("spectral_df30", 30.)):
            result = spectral(priced, t, df, prepare(priced, t))[0]
            other = spectral(priced, polluted, df, prepare(priced, polluted))[0]
            np.testing.assert_array_equal(result, other)
            np.testing.assert_allclose(result[0], target["arms"][name], atol=1e-10, rtol=0)
            checks.append([league, name, target["id"]])
        gain = [{**r, "baseline": r["arms"]["opportunity"]} for r in previous]
        for r in t+polluted:
            r["baseline"] = r["arms"]["opportunity"]
        result, meta, _ = advantage(gain, t, 3.)
        other, other_meta, _ = advantage(gain, polluted, 3.)
        np.testing.assert_array_equal(result, other)
        assert meta == other_meta
        np.testing.assert_allclose(result[0], target["arms"]["complete_chain"], atol=1e-12)
        checks += [[league, "draw_offset", target["id"]], [league, "opportunity", target["id"]],
                   [league, "advantage", target["id"]]]
        print(league, len(checks), "actual component pollution checks", flush=True)
    save(out/"component_verification.json", {"status": "PASS_COMPONENT_POLLUTION",
        "checks": checks, "count": len(checks), "actual_saved_spectral_and_advantage_readback": 15,
        "source_hashes": {str(p): digest(p) for p in (Path(__file__), out/"oof.json")},
        "scope": "real_prior_fold_per_league_all_components", "production_activation": False})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    verify(p.parse_args().work.resolve())
