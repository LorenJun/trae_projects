"""第112轮固定365场过程诊断；矩匹配高斯评分不是混合似然。"""
import argparse
import hashlib
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_outcome_trend import OutcomeHistory


def execute(workspace, output):
    assert not output.exists() and output.parent.is_dir()
    dirs = [workspace/f"change_direction_round{n}_2026-10-31" for n in (111, 112)]
    hashes = {}
    for n, directory in zip((111, 112), dirs):
        receipt = workspace/f"change_direction_round{n}_verification_2026-10-31.json"
        assert load(receipt)["status"] == "PASS"
        hashes.update(load(directory/"source_hashes.json"))
        for p in (receipt, directory/"features.json", directory/"causal_history.json"):
            hashes[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    source = workspace/"change_direction_recovered_history_2026-10-31/raw.json"
    hashes[str(Path(__file__))] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    hashes[str(source)] = hashlib.sha256(source.read_bytes()).hexdigest()
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
    raw = load(source)
    history = OutcomeHistory(raw, True)
    indices = [{r["id"]: r for r in load(d/"features.json")} for d in dirs]
    ri = {r["id"]: r for r in raw}
    scored, excluded, moments, scores_checked = [], [], 0, 0
    for r in raw:
        if r["season"] != "2026":
            continue
        assert (r["id"] in indices[0]) == (r["id"] in indices[1])
        if r["id"] not in indices[0]:
            excluded.append({"id": r["id"], "league": r["league"], "date": r["date"],
                             "reason": "no_frozen_native_feature_cold_start"})
            continue
        features = [idx[r["id"]] for idx in indices]
        assert features[0]["cp_dependency_ids"] == features[1]["cp_dependency_ids"]
        cells = []
        for side in (0, 1):
            vectors = []
            for feat in features:
                cp = np.asarray(feat["cp_features"])
                assert cp.shape == (44,)
                vectors.append(cp[22:]+(1 if side == 0 else -1)*cp[:22]/2)
            past = [ri[key] for key in features[0]["cp_dependency_ids"][side]]
            team = r[("home_id", "away_id")[side]]
            assert past and all(q["league"] == r["league"] and q["date"] < r["date"] for q in past)
            values = [history.observation(q, 0 if q["home_id"] == team else 1)[0] for q in past]
            actual = history.observation(r, side)[0]
            for c in range(4):
                a = float(vectors[0][c])
                b = math.fsum(float(v[c]) for v in values)/len(values)
                variance = float(vectors[0][c+12])**2
                mean = .5*a+.5*b
                second = .5*(variance+a*a)+.5*(variance+b*b)
                mixed_var = second-mean*mean
                assert abs(vectors[0][c+4]-(a-b)) < 1e-12
                assert abs(vectors[1][c]-mean) < 1e-12
                assert abs(vectors[1][c+12]**2-mixed_var) < 1e-12
                moments += 1
                scores = {}
                for arm, mu, var in (("frozen111_trend", a, variance),
                                     ("frozen112_moment_gaussian", mean, mixed_var)):
                    error = float(actual[c])-mu
                    loss = .5*np.log(2*np.pi*var)+.5*error**2/var
                    independent = math.log(math.sqrt(2*math.pi)*math.sqrt(var))+.5*(error/math.sqrt(var))**2
                    assert abs(loss-independent) < 1e-12
                    scores_checked += 1
                    scores[arm] = {"nll": float(loss), "squared_error": error**2,
                                   "inside95": int(abs(error) <= 1.959963984540054*math.sqrt(var))}
                cells.append({"side": side, "channel": c, "scores": scores})
        scored.append({"id": r["id"], "league": r["league"], "date": r["date"], "cells": cells})
    assert (len(scored), len(excluded), moments, scores_checked) == (365, 39, 2920, 5840)
    groups = {"all": scored, **{lg: [r for r in scored if r["league"] == lg]
                               for lg in sorted({r["league"] for r in scored})}}
    summary = {}
    for group, rows in groups.items():
        summary[group] = {"matches": len(rows), "coupled_team_channel_cells": len(rows)*8}
        for arm in ("frozen111_trend", "frozen112_moment_gaussian"):
            summary[group][arm] = {metric: [
                math.fsum(c["scores"][arm][metric] for r in rows for c in r["cells"]
                          if c["channel"] == channel)/(2*len(rows)) for channel in range(4)]
                for metric in ("nll", "squared_error", "inside95")}
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
    save(output, {"status": "PASS_POSTMATCH_PROCESS_DIAGNOSTIC_ONLY",
                  "channels": ["goals_for", "goals_against", "npxg_for", "npxg_against"],
                  "current_season_raw_matches": 404, "scored_matches": 365, "exclusions": excluded,
                  "independent_mixture_moments": moments, "independent_scalar_scores": scores_checked,
                  "summary": summary, "rows": scored, "checks": history.checks, "source_hashes": hashes,
                  "production_activation": False, "goal_achieved": False,
                  "risks": ["Moment Gaussian score is not exact mixture likelihood.",
                            "Previously inspected history; no parameter selection from this diagnostic.",
                            "Coupled channels do not enlarge the match denominator.",
                            "Process diagnostic does not replace full258 Top1 evaluation."]})
    print("MEAN_SHRINK_PROCESS_PASS", summary["all"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve())
