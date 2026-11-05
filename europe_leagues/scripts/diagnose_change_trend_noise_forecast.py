"""冻结月初参数的下一场过程预测诊断；不以过程质量代替Top1成绩。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_process_changepoint import ProcessHistory
from scripts.research_change_causal_opponent_changepoint import age_days


def execute(workspace, output):
    assert not output.exists() and output.parent.is_dir()
    source = workspace/"change_direction_recovered_history_2026-10-31"
    fixed = workspace/"change_direction_round107_2026-10-31"
    learned = workspace/"change_direction_round108_2026-10-31"
    raw = load(source/"raw.json")
    history = ProcessHistory(raw)
    indexes = [{r["id"]: r for r in load(p/"features.json")} for p in (fixed, learned)]
    noise = {(r["league"], r["month"]): r for r in load(learned/"causal_history.json")["monthly_noises"]}
    hashes = {}
    for p in (fixed, learned):
        for name, digest in load(p/"source_hashes.json").items():
            assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == digest, name
            hashes[name] = digest
    paths = [source/"raw.json", fixed/"features.json", learned/"features.json",
             learned/"causal_history.json", Path(__file__)]
    paths += [ROOT/"scripts"/name for name in (
        "research_change_causal_process_changepoint.py",
        "research_change_causal_opponent_changepoint.py")]
    hashes.update({str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    scored, exclusions = [], []
    for r in raw:
        if r["season"] != "2026":
            continue
        if not all(r["id"] in idx for idx in indexes):
            exclusions.append({"id": r["id"], "league": r["league"], "date": r["date"],
                "reason": "no_frozen_native_feature_cold_start"})
            continue
        a, b = [idx[r["id"]] for idx in indexes]
        assert a["cp_dependency_ids"] == b["cp_dependency_ids"]
        month = r["date"][:7]+"-01"
        assert b["noise_freeze_key"] == [r["league"], month]
        parameters = noise[r["league"], month]
        for dep in parameters["dependencies"]:
            for identity in dep["ids"]:
                # Raw records, including cold-start records, remain authoritative.
                match = next(q for q in history.leagues[r["league"]] if q["id"] == identity)
                assert 2 <= age_days(month, match["date"]) <= 120
        scores = {}
        for name, feat in (("fixed", a), ("learned", b)):
            vector = np.array(feat["cp_features"])
            dif, avg = vector[:22], vector[22:]
            teams = [avg+.5*dif, avg-.5*dif]
            actuals, means, deviations = [], [], []
            for side, team_vector in enumerate(teams):
                assert all(q["date"] < r["date"] for q, s in history.teams[
                    r["league"], r[("home_id", "away_id")[side]]] if q["id"] in feat["cp_dependency_ids"][side])
                actuals.append(history.observation(r, side)[0])
                means.append(team_vector[:4])
                deviations.append(team_vector[12:16])
            actuals, means, deviations = map(np.array, (actuals, means, deviations))
            assert (deviations > 0).all()
            error = actuals-means
            scores[name] = {
                "nll": (.5*np.log(2*np.pi*deviations**2)+.5*(error/deviations)**2).tolist(),
                "squared_error": (error**2).tolist(),
                "inside95": (np.abs(error) <= 1.959963984540054*deviations).astype(int).tolist()}
        scored.append({"id": r["id"], "league": r["league"], "date": r["date"],
            "month": month, "noise_fallback": parameters["observations"] < 64,
            "scores": scores})
    assert scored and len(scored) == len({r["id"] for r in scored})
    groups = {"all": scored}
    groups.update({lg: [r for r in scored if r["league"] == lg]
                   for lg in sorted({r["league"] for r in scored})})
    summary = {}
    for name, rows in groups.items():
        result = {"matches": len(rows), "coupled_team_channel_cells": 8*len(rows),
                  "fallback_matches": sum(r["noise_fallback"] for r in rows)}
        for arm in ("fixed", "learned"):
            result[arm] = {metric: np.array([r["scores"][arm][metric] for r in rows]).mean(
                axis=(0, 1)).tolist() for metric in ("nll", "squared_error", "inside95")}
        result["learned_minus_fixed_nll"] = (np.array(result["learned"]["nll"])-
                                              result["fixed"]["nll"]).tolist()
        summary[name] = result
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    save(output, {"status": "PASS_POSTMATCH_PROCESS_DIAGNOSTIC_ONLY",
        "channels": ["npxg_for", "npxg_against", "deep_for", "deep_against"],
        "current_season_raw_matches": len(scored)+len(exclusions),
        "current_season_scored_matches": len(scored), "exclusions": exclusions,
        "summary": summary, "rows": scored,
        "source_hashes": hashes, "production_activation": False, "goal_achieved": False,
        "risks": ["Current season historical process observations used only for scoring.",
            "Forecasts are reconstructed from frozen pre-fixture feature vectors.",
            "Both sides share underlying events; 8 cells per match are not independent samples.",
            "No Top1 selection, no untouched holdout claim, no replacement of full258 evaluation."]})
    print("PROCESS_FORECAST_DIAGNOSTIC_PASS", summary, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve())
