"""第117轮365场冻结过程误差；独立原始观测与整日配对复核。"""
import argparse
import hashlib
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_causal_outcome_trend import OutcomeHistory
from scripts.research_change_paired_weight_math import verify_weights
from scripts.research_change_three_seasons import load, save
from scripts.diagnose_change_paired_process_report import render

ARMS = ("frozen116_split", "frozen117_paired")
METRICS = ("squared_error", "absolute_error", "error")


def summarize_days(rows, channels, side_count):
    dates = sorted({r["date"] for r in rows})
    counts, sums = [], []
    for day in dates:
        selected = [r for r in rows if r["date"] == day]
        counts.append(side_count*len(selected))
        sums.append([[[math.fsum(c["scores"][arm][metric] for r in selected
                                 for c in r["cells"] if c["channel"] == channel)
                       for channel in range(channels)] for metric in METRICS] for arm in ARMS])
    counts, sums = np.asarray(counts), np.asarray(sums)
    assert sums.shape == (len(dates), 2, 3, channels)
    points = sums.sum(axis=0)/counts.sum()
    differences = sums[:, 1]-sums[:, 0]
    sampled = np.random.default_rng(117).integers(0, len(dates), (10000, len(dates)))
    draws = differences[sampled].sum(axis=1)/counts[sampled].sum(axis=1)[:, None, None]
    bounds = np.quantile(draws, [.025, .975], axis=0)
    assert np.isfinite(draws).all()
    checks = {"independent_scalar_arm_points": 0, "independent_scalar_difference_points": 0,
              "independent_scalar_first_draw": 0, "independent_scalar_interval_bounds": 0}
    for m, metric in enumerate(METRICS):
        for channel in range(channels):
            independent = []
            for a, arm in enumerate(ARMS):
                value = math.fsum(c["scores"][arm][metric] for r in rows for c in r["cells"]
                                  if c["channel"] == channel)/(side_count*len(rows))
                assert abs(value-float(points[a, m, channel])) < 1e-12
                independent.append(value)
                checks["independent_scalar_arm_points"] += 1
            delta = math.fsum(
                c["scores"][ARMS[1]][metric]-c["scores"][ARMS[0]][metric]
                for r in rows for c in r["cells"] if c["channel"] == channel)/(side_count*len(rows))
            assert abs(delta-(independent[1]-independent[0])) < 1e-12
            checks["independent_scalar_difference_points"] += 1
            first = math.fsum(float(differences[day, m, channel]) for day in sampled[0])/sum(
                int(counts[day]) for day in sampled[0])
            assert abs(first-float(draws[0, m, channel])) < 1e-12
            checks["independent_scalar_first_draw"] += 1
            ordered = sorted(float(v) for v in draws[:, m, channel])
            for b, p in enumerate((.025, .975)):
                position = 9999*p
                lower, upper = math.floor(position), math.ceil(position)
                independent_bound = ordered[lower]+(position-lower)*(ordered[upper]-ordered[lower])
                assert abs(independent_bound-float(bounds[b, m, channel])) < 1e-12
                checks["independent_scalar_interval_bounds"] += 1
    return {"matches": len(rows), "whole_days": len(dates), "repetitions": 10000, "seed": 117,
            "scores": {arm: {metric: points[a, m].tolist() for m, metric in enumerate(METRICS)}
                       for a, arm in enumerate(ARMS)},
            "paired_minus_split": {metric: (points[1, m]-points[0, m]).tolist()
                                   for m, metric in enumerate(METRICS)},
            "descriptive_95pct_interval": {metric: bounds[:, m].T.tolist()
                                         for m, metric in enumerate(METRICS)}, "checks": checks}


def score(error):
    squared = error*error
    assert squared >= 0 and math.isfinite(error)
    return {"error": error, "absolute_error": abs(error), "squared_error": squared}


def execute(workspace, output):
    assert output.parent.is_dir() and not output.exists()
    assert load(workspace/"change_direction_round117_pipeline_2026-11-01.json")["status"] == "PASS"
    directories = {n: workspace/f"change_direction_round{n}_2026-10-31" for n in (111, 116, 117)}
    hashes = {}
    for number, directory in directories.items():
        verification = workspace/f"change_direction_round{number}_verification_2026-10-31.json"
        assert load(verification)["status"] == "PASS"
        for p, digest in load(directory/"source_hashes.json").items():
            assert p not in hashes or hashes[p] == digest, p
            hashes[p] = digest
        for p in (verification, directory/"features.json", directory/"causal_history.json"):
            hashes[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    source = workspace/"change_direction_recovered_history_2026-10-31/raw.json"
    for p in (source, Path(__file__).resolve(), ROOT/"scripts/diagnose_change_paired_process_report.py"):
        hashes[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
    raw = load(source)
    ri = {r["id"]: r for r in raw}
    indices = {n: {r["id"]: r for r in load(d/"features.json")} for n, d in directories.items()}
    prior_audit = load(directories[116]/"causal_history.json")
    audit = load(directories[117]/"causal_history.json")
    assert {key: audit[key] for key in prior_audit} == prior_audit
    split = {(r["league"], r["month"]): r for r in prior_audit["monthly_split_weights"]}
    paired = {(r["league"], r["month"]): r for r in audit["monthly_paired_weights"]}
    checks = {"independent_means": 0, "independent_scalar_errors": 0,
              "independent_relative_error_coordinates": 0}
    for key, weights in paired.items():
        assert all(weights[field] == split[key][field] for field in
                   ("cells", "training_ids", "dependency_ids", "cold_start_excluded_ids"))
        assert all(ri[k]["league"] == key[0] and ri[k]["date"] < key[1]
                   for k in weights["dependency_ids"])
        for field, count in verify_weights(weights["cells"], weights["weights"]).items():
            checks[field] = checks.get(field, 0)+count
    history = OutcomeHistory(raw, True)
    collections = {key: [] for key in ("team_channels", "attack_difference",
                                     "reverse_defense_difference", "paired_advantage")}
    excluded = []
    for r in raw:
        if r["season"] != "2026":
            continue
        assert len({r["id"] in index for index in indices.values()}) == 1
        if r["id"] not in indices[111]:
            excluded.append({"id": r["id"], "league": r["league"], "date": r["date"],
                             "reason": "no_frozen_native_feature_cold_start"})
            continue
        parents = {n: index[r["id"]] for n, index in indices.items()}
        assert all(parents[n]["cp_dependency_ids"] == parents[111]["cp_dependency_ids"]
                   for n in (116, 117))
        key = tuple(parents[117]["mixture_freeze_key"])
        assert key == tuple(parents[116]["mixture_freeze_key"])
        cells, errors = [], {}
        for side, sign in enumerate((1, -1)):
            cp = np.asarray(parents[111]["cp_features"])
            original = cp[22:]+sign*cp[:22]/2
            team = r[("home_id", "away_id")[side]]
            previous = [ri[k] for k in parents[111]["cp_dependency_ids"][side]]
            assert previous and all(p["date"] < r["date"] and p["league"] == r["league"]
                                    for p in previous)
            values = [history.observation(p, 0 if p["home_id"] == team else 1)[0] for p in previous]
            target = history.observation(r, side)[0]
            for channel in range(4):
                mean = math.fsum(float(v[channel]) for v in values)/len(values)
                trend = float(original[channel])
                assert abs(mean-(trend-float(original[4+channel]))) < 1e-12
                scores = {}
                for arm, n, weight in ((ARMS[0], 116, split[key]["weights"][channel]),
                                       (ARMS[1], 117, paired[key]["weights"][channel])):
                    scalar_mean = mean+float(weight)*(trend-mean)
                    observed_mean = parents[n]["cp_features"][4+channel]+sign*parents[n]["cp_features"][channel]/2
                    assert abs(scalar_mean-observed_mean) < 1e-12
                    checks["independent_means"] += 1
                    error = float(target[channel])-scalar_mean
                    assert abs(error*error-(float(target[channel])**2-
                                          2*float(target[channel])*scalar_mean+scalar_mean**2)) < 1e-12
                    errors[arm, side, channel] = (error, float(target[channel]), scalar_mean)
                    scores[arm] = score(error)
                    checks["independent_scalar_errors"] += 1
                cells.append({"side": side, "channel": channel, "scores": scores})
        base = {k: r[k] for k in ("id", "date", "league")}
        collections["team_channels"].append({**base, "cells": cells})
        for kind in ("attack_difference", "reverse_defense_difference", "paired_advantage"):
            relative_cells = []
            for process in (0, 1):
                attack, defense = 2*process, 2*process+1
                scores = {}
                for arm in ARMS:
                    a, b, c, d = [errors[arm, side, channel] for side, channel in
                                  ((0, attack), (1, attack), (1, defense), (0, defense))]
                    if kind == "attack_difference":
                        scalar, independent = (a[1]-b[1])-(a[2]-b[2]), a[0]-b[0]
                    elif kind == "reverse_defense_difference":
                        scalar, independent = (c[1]-d[1])-(c[2]-d[2]), c[0]-d[0]
                    else:
                        scalar = ((a[1]-b[1]+c[1]-d[1])-(a[2]-b[2]+c[2]-d[2]))/2
                        independent = (a[0]-b[0]+c[0]-d[0])/2
                    assert abs(scalar-independent) < 1e-12
                    scores[arm] = score(scalar)
                    checks["independent_relative_error_coordinates"] += 1
                relative_cells.append({"channel": process, "scores": scores})
            collections[kind].append({**base, "cells": relative_cells})
    assert len(collections["team_channels"]) == 365 and len(excluded) == 39
    assert checks["independent_means"] == checks["independent_scalar_errors"] == 5840
    assert checks["independent_relative_error_coordinates"] == 4380
    groups = ["all"]+sorted({r["league"] for r in collections["team_channels"]})
    summary = {}
    for kind, rows in collections.items():
        summary[kind] = {}
        channels, side_count = (4, 2) if kind == "team_channels" else (2, 1)
        for group in groups:
            selected = rows if group == "all" else [r for r in rows if r["league"] == group]
            result = summarize_days(selected, channels, side_count)
            summary[kind][group] = result
            for field, count in result["checks"].items():
                checks[field] = checks.get(field, 0)+count
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
    save(output, {"status": "PASS_POSTMATCH_PAIRED_PROCESS_DIAGNOSTIC_ONLY",
                  "current_season_raw_matches": 404, "scored_matches": 365,
                  "exclusions": excluded, "summary": summary, "rows": collections,
                  "checks": checks, "history_checks": history.checks, "source_hashes": hashes,
                  "production_activation": False, "goal_achieved": False,
                  "risks": ["365 frozen native matches do not replace full258 three-market Top1.",
                            "Coupled team/channel cells are not independent fixtures.",
                            "No invented variance, intensity, density NLL or coverage.",
                            "Whole-day intervals are descriptive; repeated research selection is uncorrected."]})
    print("PAIRED_PROCESS_DIAGNOSTIC_PASS", summary["paired_advantage"]["all"], checks, flush=True)
    report = output.with_suffix(".md")
    assert not report.exists()
    text = render(workspace, output)
    report.write_text(text)
    assert report.read_text() == text
    print("PAIRED_PROCESS_REPORT_PASS", str(report), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve())
