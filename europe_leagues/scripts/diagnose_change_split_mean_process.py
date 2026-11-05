"""第116轮真实365场均值误差诊断；不用于选参或代替258场Top1。"""
import argparse
import hashlib
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_causal_outcome_trend import OutcomeHistory
from scripts.research_change_split_weight_math import verify_weights
from scripts.research_change_three_seasons import load, save


def paired_day_errors(data, seed=116, repetitions=10000,
                      channels=4, observations_per_match=2):
    """Resample complete days jointly for both frozen arms and all channels."""
    dates = sorted({r["date"] for r in data})
    counts, totals = [], []
    metrics = ("squared_error", "absolute_error", "error")
    arms = ("frozen114_shared", "frozen116_split")
    for day in dates:
        matches = [r for r in data if r["date"] == day]
        counts.append(observations_per_match*len(matches))
        totals.append([[math.fsum(
            c["scores"][arms[1]][metric]-c["scores"][arms[0]][metric]
            for r in matches for c in r["cells"] if c["channel"] == channel)
            for channel in range(channels)] for metric in metrics])
    totals, counts = np.asarray(totals), np.asarray(counts)
    sampled = np.random.default_rng(seed).integers(0, len(dates),
                                                   (repetitions, len(dates)))
    bootstrap = totals[sampled].sum(axis=1)/counts[sampled].sum(axis=1)[:, None, None]
    delta = totals.sum(axis=0)/counts.sum()
    # Match-paired arithmetic independently confirms the clustered point estimate.
    for m, metric in enumerate(metrics):
        for channel in range(channels):
            scalar = math.fsum(
                c["scores"][arms[1]][metric]-c["scores"][arms[0]][metric]
                for r in data for c in r["cells"] if c["channel"] == channel)/(
                    observations_per_match*len(data))
            assert abs(scalar-float(delta[m, channel])) < 1e-12
    assert bootstrap.shape == (repetitions, 3, channels) and np.isfinite(bootstrap).all()
    bounds = np.quantile(bootstrap, [.025, .975], axis=0)
    for m in range(3):
        for channel in range(channels):
            scalar_draw = math.fsum(float(totals[day, m, channel]) for day in sampled[0])/sum(
                int(counts[day]) for day in sampled[0])
            assert abs(scalar_draw-float(bootstrap[0, m, channel])) < 1e-12
            ordered = sorted(float(v) for v in bootstrap[:, m, channel])
            for b, probability in enumerate((.025, .975)):
                position = (repetitions-1)*probability
                lower, upper = math.floor(position), math.ceil(position)
                expected = ordered[lower]+(position-lower)*(ordered[upper]-ordered[lower])
                assert abs(expected-float(bounds[b, m, channel])) < 1e-12
    return {"whole_days": len(dates), "repetitions": repetitions, "seed": seed,
            "checks": {"scalar_paired_points": 3*channels, "scalar_first_draw": 3*channels,
                       "scalar_interval_bounds": 6*channels},
            "split_minus_shared": {metric: delta[m].tolist()
                                   for m, metric in enumerate(metrics)},
            "descriptive_95pct_interval": {
                metric: bounds[:, m].T.tolist()
                for m, metric in enumerate(metrics)},
            "interval_scope": "Paired whole-day empirical diagnostic; no multiple-selection correction."}


def execute(workspace, output):
    assert output.parent.is_dir() and not output.exists()
    dirs = {n: workspace/f"change_direction_round{n}_2026-10-31"
            for n in (111, 114, 115, 116)}
    hashes = {}
    for n, directory in dirs.items():
        receipt = workspace/f"change_direction_round{n}_verification_2026-10-31.json"
        assert load(receipt)["status"] == "PASS"
        for p, digest in load(directory/"source_hashes.json").items():
            assert p not in hashes or hashes[p] == digest, p
            hashes[p] = digest
        for p in (receipt, directory/"features.json", directory/"causal_history.json"):
            hashes[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    source = workspace/"change_direction_recovered_history_2026-10-31/raw.json"
    hashes[str(source)] = hashlib.sha256(source.read_bytes()).hexdigest()
    hashes[str(Path(__file__))] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
    raw = load(source)
    ri = {r["id"]: r for r in raw}
    indices = {n: {r["id"]: r for r in load(d/"features.json")} for n, d in dirs.items()}
    history = OutcomeHistory(raw, True)
    parent_audit = load(dirs[114]/"causal_history.json")
    audit = load(dirs[116]/"causal_history.json")
    assert {k: audit[k] for k in parent_audit} == parent_audit
    split = {(v["league"], v["month"]): v for v in audit["monthly_split_weights"]}
    shared = {(v["league"], v["month"]): v for v in parent_audit["monthly_mixture_weights"]}
    checks = {"independent_split_channel_optima": 0,
              "independent_shared_constraint_equalities": 0,
              "independent_means": 0, "independent_scalar_errors": 0}
    for key, value in split.items():
        parent = shared[key]
        for field in ("cells", "training_ids", "dependency_ids", "cold_start_excluded_ids"):
            assert value[field] == parent[field]
        assert all(ri[k]["date"] < value["month"] and ri[k]["league"] == value["league"]
                   for k in value["dependency_ids"])
        for field, count in verify_weights(value["cells"], value["weights"],
                                           parent["weights"]).items():
            checks[field] += count
    rows, excluded = [], []
    relative_rows = {name: [] for name in
                     ("home_minus_away_attack", "away_minus_home_defense", "paired_advantage")}
    for r in raw:
        if r["season"] != "2026":
            continue
        assert len({r["id"] in index for index in indices.values()}) == 1
        if r["id"] not in indices[111]:
            excluded.append({"id": r["id"], "league": r["league"], "date": r["date"],
                             "reason": "no_frozen_native_feature_cold_start"})
            continue
        parents = {n: index[r["id"]] for n, index in indices.items()}
        assert all(q["cp_dependency_ids"] == parents[111]["cp_dependency_ids"]
                   for q in parents.values())
        key = tuple(parents[116]["mixture_freeze_key"])
        cells, targets, means_by_side = [], [], []
        for side, sign in enumerate((1, -1)):
            vectors = {}
            for n, dimension in ((111, 22), (114, 14), (115, 4), (116, 4)):
                cp = np.asarray(parents[n]["cp_features"])
                assert cp.shape == (2*dimension,)
                vectors[n] = cp[dimension:]+sign*cp[:dimension]/2
            team = r[("home_id", "away_id")[side]]
            past = [ri[k] for k in parents[111]["cp_dependency_ids"][side]]
            assert past and all(p["date"] < r["date"] and p["league"] == r["league"]
                                for p in past)
            observations = [history.observation(p, 0 if p["home_id"] == team else 1)[0]
                            for p in past]
            target = history.observation(r, side)[0]
            targets.append(target)
            means_by_side.append({"frozen114_shared": [], "frozen116_split": []})
            for c in range(4):
                a = float(vectors[111][c])
                b = math.fsum(float(v[c]) for v in observations)/len(observations)
                shared_mean = b+shared[key]["weights"][c//2]*(a-b)
                split_mean = b+split[key]["weights"][c]*(a-b)
                assert abs(shared_mean-float(vectors[114][c])) < 1e-12
                assert abs(shared_mean-float(vectors[115][c])) < 1e-12
                assert abs(split_mean-float(vectors[116][c])) < 1e-12
                checks["independent_means"] += 3
                scores = {}
                for arm, mean in (("frozen114_shared", shared_mean),
                                  ("frozen116_split", split_mean)):
                    means_by_side[side][arm].append(mean)
                    error = float(target[c])-mean
                    squared = error*error
                    assert abs(squared-(float(target[c])**2-2*float(target[c])*mean+mean**2)) < 1e-12
                    scores[arm] = {"squared_error": squared, "error": error,
                                   "absolute_error": abs(error)}
                    checks["independent_scalar_errors"] += 1
                cells.append({"side": side, "channel": c, "scores": scores})
        for name, relative in relative_rows.items():
            relative_cells = []
            for process in (0, 1):
                attack, defense = 2*process, 2*process+1
                actual_attack = float(targets[0][attack]-targets[1][attack])
                actual_defense = float(targets[1][defense]-targets[0][defense])
                actual = (actual_attack if name == "home_minus_away_attack" else
                          actual_defense if name == "away_minus_home_defense" else
                          (actual_attack+actual_defense)/2)
                scores = {}
                for arm in ("frozen114_shared", "frozen116_split"):
                    a = means_by_side[0][arm][attack]-means_by_side[1][arm][attack]
                    d = means_by_side[1][arm][defense]-means_by_side[0][arm][defense]
                    predicted = (a if name == "home_minus_away_attack" else
                                 d if name == "away_minus_home_defense" else (a+d)/2)
                    error = actual-predicted
                    side_errors = [
                        float(targets[side][c])-means_by_side[side][arm][c]
                        for side, c in ((0, attack), (1, attack), (1, defense), (0, defense))]
                    independently = (side_errors[0]-side_errors[1] if
                                     name == "home_minus_away_attack" else
                                     side_errors[2]-side_errors[3] if
                                     name == "away_minus_home_defense" else
                                     (side_errors[0]-side_errors[1]+side_errors[2]-side_errors[3])/2)
                    assert abs(error-independently) < 1e-12
                    scores[arm] = {"squared_error": error*error, "absolute_error": abs(error),
                                   "error": error}
                    checks.setdefault("independent_relative_error_coordinates", 0)
                    checks["independent_relative_error_coordinates"] += 1
                relative_cells.append({"channel": process, "scores": scores})
            relative.append({"id": r["id"], "date": r["date"], "league": r["league"],
                             "cells": relative_cells})
        rows.append({"id": r["id"], "league": r["league"], "date": r["date"], "cells": cells})
    assert len(rows) == 365 and len(excluded) == 39
    assert checks["independent_means"] == 8760 and checks["independent_scalar_errors"] == 5840
    assert checks["independent_relative_error_coordinates"] == 4380
    groups = {"all": rows, **{l: [r for r in rows if r["league"] == l]
                             for l in sorted({r["league"] for r in rows})}}
    summary = {}
    for group, data in groups.items():
        summary[group] = {"matches": len(data), "coupled_team_channel_cells": len(data)*8}
        for arm in ("frozen114_shared", "frozen116_split"):
            summary[group][arm] = {metric: [
                math.fsum(c["scores"][arm][metric] for r in data for c in r["cells"]
                          if c["channel"] == channel)/(2*len(data)) for channel in range(4)]
                for metric in ("squared_error", "error", "absolute_error")}
        summary[group]["paired_day_error_diagnostic"] = paired_day_errors(data)
        for name, count in summary[group]["paired_day_error_diagnostic"]["checks"].items():
            field = "independent_day_"+name
            checks[field] = checks.get(field, 0)+count
    relative_summary = {}
    for name, data in relative_rows.items():
        relative_summary[name] = {}
        for group, group_rows in groups.items():
            identities = {r["id"] for r in group_rows}
            selected = [r for r in data if r["id"] in identities]
            assert len(selected) == len(group_rows)
            value = {"matches": len(selected), "processes": ["goals", "npxg"]}
            for arm in ("frozen114_shared", "frozen116_split"):
                value[arm] = {metric: [
                    math.fsum(c["scores"][arm][metric] for r in selected for c in r["cells"]
                              if c["channel"] == channel)/len(selected) for channel in (0, 1)]
                    for metric in ("squared_error", "absolute_error", "error")}
            value["paired_day_error_diagnostic"] = paired_day_errors(
                selected, channels=2, observations_per_match=1)
            relative_summary[name][group] = value
            for field, count in value["paired_day_error_diagnostic"]["checks"].items():
                check = "independent_day_"+field
                checks[check] = checks.get(check, 0)+count
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
    save(output, {"status": "PASS_POSTMATCH_PROCESS_MEAN_DIAGNOSTIC_ONLY",
                  "channels": ["goals_for", "goals_against", "npxg_for", "npxg_against"],
                  "current_season_raw_matches": 404, "scored_matches": 365,
                  "exclusions": excluded, "checks": checks, "history_checks": history.checks,
                  "summary": summary, "rows": rows, "source_hashes": hashes,
                  "relative_summary": relative_summary, "relative_rows": relative_rows,
                  "production_activation": False, "goal_achieved": False,
                  "risks": ["Frozen mean error only; no invented variance or density score.",
                            "Coupled cells do not enlarge match denominator.",
                            "Day intervals are descriptive and do not adjust repeated research selection.",
                            "Inspected history, not untouched holdout or parameter selection.",
                            "Does not replace full258 Top1 evaluation."]})
    print("SPLIT_MEAN_PROCESS_PASS", summary["all"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve())
