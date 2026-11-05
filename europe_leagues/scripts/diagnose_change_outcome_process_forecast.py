"""第111轮冻结双过程预测的完整赛季诊断，不用于事后选择。"""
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
    directory = workspace/"change_direction_round111_2026-10-31"
    receipt = workspace/"change_direction_round111_verification_2026-10-31.json"
    assert load(receipt)["status"] == "PASS"
    source = workspace/"change_direction_recovered_history_2026-10-31/raw.json"
    raw = load(source)
    history = OutcomeHistory(raw, True)
    index = {r["id"]: r for r in load(directory/"features.json")}
    raw_index = {r["id"]: r for r in raw}
    hashes = load(directory/"source_hashes.json")
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    for p in (Path(__file__), source, receipt, directory/"features.json", directory/"causal_history.json"):
        hashes[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    scored, excluded = [], []
    scalar_cells = 0
    for r in raw:
        if r["season"] != "2026":
            continue
        if r["id"] not in index:
            excluded.append({"id": r["id"], "league": r["league"], "date": r["date"],
                             "reason": "no_frozen_native_feature_cold_start"})
            continue
        feat = index[r["id"]]
        cp = np.asarray(feat["cp_features"])
        assert cp.shape == (44,) and feat["noise_freeze_key"] == [r["league"], r["date"][:7]+"-01"]
        cells = []
        for side in (0, 1):
            vector = cp[22:]+(1 if side == 0 else -1)*cp[:22]/2
            past = [raw_index[key] for key in feat["cp_dependency_ids"][side]]
            team = r[("home_id", "away_id")[side]]
            assert past and all(q["league"] == r["league"] and q["date"] < r["date"] for q in past)
            values = np.array([history.observation(q, 0 if q["home_id"] == team else 1)[0] for q in past])
            actual = history.observation(r, side)[0]
            forecasts = {"trend": vector[:4], "historical_mean": values.mean(axis=0),
                         "last_observation": values[-1]}
            deviation = vector[12:16]
            assert min(deviation) > 0
            for channel in range(4):
                scores = {}
                for name, mean in forecasts.items():
                    error = actual[channel]-mean[channel]
                    variance = deviation[channel]**2
                    loss = .5*np.log(2*np.pi*variance)+.5*error**2/variance
                    independent = math.log(math.sqrt(2*math.pi)*float(deviation[channel]))+.5*(
                        float(error)/float(deviation[channel]))**2
                    assert abs(loss-independent) < 1e-12
                    scalar_cells += 1
                    scores[name] = {"nll": float(loss), "squared_error": float(error**2),
                                    "inside95": int(abs(error) <= 1.959963984540054*deviation[channel])}
                cells.append({"side": side, "channel": channel, "scores": scores})
        scored.append({"id": r["id"], "league": r["league"], "date": r["date"], "cells": cells})
    assert len(scored)+len(excluded) == 404 and len(scored) == 365 and len(excluded) == 39
    groups = {"all": scored, **{lg: [r for r in scored if r["league"] == lg]
                               for lg in sorted({r["league"] for r in scored})}}
    summary = {}
    for group, rows in groups.items():
        values = {"matches": len(rows), "coupled_team_channel_cells": len(rows)*8}
        for arm in ("trend", "historical_mean", "last_observation"):
            values[arm] = {}
            for metric in ("nll", "squared_error", "inside95"):
                values[arm][metric] = [sum(c["scores"][arm][metric] for r in rows for c in r["cells"]
                                          if c["channel"] == channel)/(2*len(rows)) for channel in range(4)]
        summary[group] = values
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    save(output, {"status": "PASS_POSTMATCH_PROCESS_DIAGNOSTIC_ONLY",
                  "channels": ["goals_for", "goals_against", "npxg_for", "npxg_against"],
                  "current_season_raw_matches": 404, "scored_matches": 365, "exclusions": excluded,
                  "independent_scalar_score_cells": scalar_cells, "checks": history.checks,
                  "summary": summary, "rows": scored, "source_hashes": hashes,
                  "production_activation": False, "goal_achieved": False,
                  "risks": ["Actual residuals only score already frozen predictions.",
                            "Same forecast variance for baselines isolates mean trajectory comparison.",
                            "Gaussian log1p approximation; not Poisson or independent 90-minute proof.",
                            "Coupled channels are not independent matches.",
                            "Previously inspected history; process score does not replace full258 Top1."]})
    print("OUTCOME_PROCESS_DIAGNOSTIC_PASS", summary["all"], scalar_cells, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve())
