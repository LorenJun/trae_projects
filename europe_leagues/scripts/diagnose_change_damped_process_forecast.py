"""三轮冻结过程预测比较，保留全部404场及冷启动分母。"""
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
    directories = {str(n): workspace/f"change_direction_round{n}_2026-10-31"
                   for n in (107, 108, 109)}
    raw = load(source/"raw.json")
    history = ProcessHistory(raw)
    indexes = {name: {r["id"]: r for r in load(p/"features.json")}
               for name, p in directories.items()}
    noises = {name: {(r["league"], r["month"]): r for r in load(p/"causal_history.json")[
        "monthly_noises"]} for name, p in directories.items() if name != "107"}
    hashes = {}
    for p in directories.values():
        for name, digest in load(p/"source_hashes.json").items():
            assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == digest, name
            hashes[name] = digest
    paths = [source/"raw.json", Path(__file__)]
    for p in directories.values():
        paths += [p/"features.json", p/"causal_history.json"]
    hashes.update({str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    scored, exclusions = [], []
    for r in raw:
        if r["season"] != "2026":
            continue
        if not all(r["id"] in idx for idx in indexes.values()):
            exclusions.append({"id": r["id"], "league": r["league"], "date": r["date"],
                "reason": "no_frozen_native_feature_cold_start"})
            continue
        month = r["date"][:7]+"-01"
        features = {name: idx[r["id"]] for name, idx in indexes.items()}
        for feat in features.values():
            assert feat["cp_dependency_ids"] == features["107"]["cp_dependency_ids"]
        fallback = {}
        for name, noise in noises.items():
            assert features[name]["noise_freeze_key"] == [r["league"], month]
            parameters = noise[r["league"], month]
            fallback[name] = parameters["observations"] < 64
            lookup = {q["id"]: q for q in history.leagues[r["league"]]}
            for dep in parameters["dependencies"]:
                assert all(2 <= age_days(month, lookup[i]["date"]) <= 120 for i in dep["ids"])
        scores = {}
        for name, feat in features.items():
            vector = np.array(feat["cp_features"])
            dif, avg = vector[:22], vector[22:]
            teams = [avg+.5*dif, avg-.5*dif]
            actuals, means, deviations = [], [], []
            for side, team_vector in enumerate(teams):
                assert all(q["date"] < r["date"] for q, s in history.teams[
                    r["league"], r[("home_id", "away_id")[side]]]
                    if q["id"] in feat["cp_dependency_ids"][side])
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
            "month": month, "noise_fallback": fallback, "scores": scores})
    assert len(scored)+len(exclusions) == 404 and len(scored) == 365 and len(exclusions) == 39
    assert len(scored) == len({r["id"] for r in scored})
    groups = {"all": scored}
    groups.update({lg: [r for r in scored if r["league"] == lg]
                   for lg in sorted({r["league"] for r in scored})})
    summary = {}
    for name, rows in groups.items():
        result = {"matches": len(rows), "coupled_team_channel_cells": 8*len(rows),
                  "fallback_matches": {n: sum(r["noise_fallback"][n] for r in rows)
                                       for n in noises}}
        for arm in directories:
            result[arm] = {metric: np.array([r["scores"][arm][metric] for r in rows]).mean(
                axis=(0, 1)).tolist() for metric in ("nll", "squared_error", "inside95")}
        for metric in ("nll", "squared_error"):
            result["109_minus_108_"+metric] = (np.array(result["109"][metric])-
                                                result["108"][metric]).tolist()
        summary[name] = result
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    save(output, {"status": "PASS_POSTMATCH_PROCESS_DIAGNOSTIC_ONLY",
        "channels": ["npxg_for", "npxg_against", "deep_for", "deep_against"],
        "current_season_raw_matches": 404, "current_season_scored_matches": 365,
        "exclusions": exclusions, "summary": summary, "rows": scored,
        "source_hashes": hashes, "production_activation": False, "goal_achieved": False,
        "risks": ["Historical process observations used only for scoring frozen forecasts.",
            "Coupled team-channel cells are not independent samples.",
            "Repeated historical research, not an untouched holdout.",
            "Process quality does not replace full258 Top1 evaluation."]})
    print("DAMPED_PROCESS_DIAGNOSTIC_PASS", summary, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve())
