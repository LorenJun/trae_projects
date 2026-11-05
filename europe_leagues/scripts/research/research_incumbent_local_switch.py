"""仅在同方向分歧的更早局部决定性对证实优势时替换实际完整链。"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research.research_incumbent_local_evidence import calculate
from scripts.research.research_incumbent_residual import save, stats, changes

CANDIDATES = ["market", "recent_poisson", "round22_best"]
SPECS = {f"{geometry}_threshold{threshold}": (geometry, threshold)
         for geometry in ("probability", "probability_state") for threshold in (.6, .7)}
POLICY = {
    "baseline": "actual_round94_best", "candidates": CANDIDATES,
    "training": "actual_current_targets_same_league_strictly_earlier_beijing_day",
    "old_market_transfer": False, "full_denominator": 258,
    "pairs": "same_ordered_baseline_candidate_top1_pair_as_target",
    "decisive": "exactly_one_correct_both_wrong_excluded_from_regret",
    "minimum_decisive_pairs": 3, "minimum_decisive_effective_size": 3,
    "beta_prior": [2, 2], "score": "(2+weighted_gains)/(4+weighted_gains+weighted_losses)",
    "choice": "largest_score_above_fixed_threshold_else_actual_baseline",
    "probability": "original_selected_probability_no_repair", "specs": SPECS,
    "previously_inspected_cohort": True, "untouched_holdout": False,
    "production_activation": False,
}


def switch(past, target, spec, scalar=False):
    geometry, threshold = spec
    b = int(np.argmax(target["baseline"]))
    _, kernel = calculate(past, target, (geometry, 30), scalar=scalar)
    weights = kernel["weights"]
    choices, evidence = [], {}
    for j, name in enumerate(CANDIDATES):
        c = int(np.argmax(target["candidates"][name]))
        pairs, decisive = [], []
        if b != c and weights:
            for i, r in enumerate(past):
                rb, rc = int(np.argmax(r["baseline"])), int(np.argmax(r["candidates"][name]))
                if (rb, rc) == (b, c):
                    pairs.append(r["id"])
                    if (rb == r["label"]) != (rc == r["label"]):
                        decisive.append((i, int(rc == r["label"])))
        gain = math.fsum(weights[i]*y for i, y in decisive)
        loss = math.fsum(weights[i]*(1-y) for i, y in decisive)
        mass = gain+loss
        ess = mass*mass/math.fsum(weights[i]**2 for i, _ in decisive) if mass else 0.
        score = (2+gain)/(4+mass)
        eligible = len(decisive) >= 3 and ess >= 3 and score > threshold and gain > loss
        evidence[name] = {"pairs":pairs, "decisive_ids":[past[i]["id"] for i, _ in decisive],
                          "weighted_gain":gain, "weighted_loss":loss, "ess":ess,
                          "score":score, "eligible":eligible}
        if eligible:
            choices.append((-score, j, name))
    chosen = min(choices)[-1] if choices else "round94_best"
    p = target["baseline"] if chosen == "round94_best" else target["candidates"][chosen]
    return p, {"chosen":chosen, "evidence":evidence}


def execute(source, output, verify):
    paths = [source/"features.json", source/"predictions.json", Path(__file__),
             ROOT/"scripts/research/research_incumbent_local_evidence.py",
             ROOT/"scripts/research/research_incumbent_residual.py"]
    hashes = {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    features, original = [json.loads(p.read_text()) for p in paths[:2]]
    fi = {r["id"]:r for r in features}
    data = []
    for r in original:
        f = fi[r["id"]]
        assert all(r[k] == f[k] for k in ("date", "league", "label", "goals"))
        candidates = {"market":r["arms"]["market"], "recent_poisson":f["recent_poisson"],
                      "round22_best":r["arms"]["round22_best"]}
        data.append({**f, "baseline":r["arms"]["round94_best"], "candidates":candidates})
    assert len(data) == len({r["id"] for r in data}) == 258
    if verify:
        assert hashes == json.loads((output/"source_hashes.json").read_text())
        assert json.loads(json.dumps(POLICY)) == json.loads((output/"policy.json").read_text())
        saved = json.loads((output/"predictions.json").read_text())
        saved_folds = json.loads((output/"folds.json").read_text())
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json", POLICY)
        save(output/"source_hashes.json", hashes)
    rows, folds = [], []
    checks = {"scalar_choices":0, "target_pollutions":0, "prior_identities":0}
    for day in sorted({r["date"] for r in data}):
        for league in sorted({r["league"] for r in data if r["date"] == day}):
            past = [r for r in data if r["league"] == league and r["date"] < day]
            targets = [r for r in data if r["league"] == league and r["date"] == day]
            fold = {"date":day, "league":league, "training_ids":[r["id"] for r in past],
                    "target_ids":[r["id"] for r in targets], "selection":{}}
            for r in past:
                assert r["date"] < day and r["league"] == league
                checks["prior_identities"] += 1
            for target in targets:
                arms = {"round94_best":target["baseline"], **target["candidates"]}
                selection = {}
                for name, spec in SPECS.items():
                    p, meta = switch(past, target, spec)
                    arms[name], selection[name] = p, meta
                    if verify:
                        ps, ms = switch(past, target, spec, scalar=True)
                        assert ps == p and ms["chosen"] == meta["chosen"]
                        for c in CANDIDATES:
                            left, right = meta["evidence"][c], ms["evidence"][c]
                            assert left["pairs"] == right["pairs"] and left["decisive_ids"] == right["decisive_ids"]
                            for k in ("weighted_gain", "weighted_loss", "ess", "score"):
                                assert abs(left[k]-right[k]) < 1e-10
                        dirty = copy.deepcopy(target)
                        dirty.update(label=2, goals=[999, 998], xg=[999., 998.])
                        assert switch(past, dirty, spec) == (p, meta)
                        checks["scalar_choices"] += 1
                        checks["target_pollutions"] += 1
                rows.append({**{k:target[k] for k in ("id", "date", "league", "label", "home", "away")},
                             "arms":arms})
                fold["selection"][target["id"]] = selection
            if verify:
                assert fold == saved_folds[len(folds)]
            folds.append(fold)
        print(day, len(rows), "verified" if verify else "switched", flush=True)
    names = list(rows[0]["arms"])
    summary = {"overall":{n:stats(rows, n) for n in names},
               "by_league":{l:{n:stats([r for r in rows if r["league"] == l], n) for n in names}
                            for l in sorted({r["league"] for r in rows})},
               "changes":{n:changes(rows, n) for n in names}}
    assert summary["overall"]["round94_best"]["hits"] == 153
    if verify:
        assert rows == saved and summary == json.loads((output/"summary.json").read_text())
        save(output/"verification.json", {"status":"PASS", **checks, "folds":len(folds)})
    else:
        save(output/"predictions.json", rows)
        save(output/"folds.json", folds)
        save(output/"summary.json", summary)
    print(json.dumps(summary["overall"], ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    execute(args.source.resolve(), args.output.resolve(), args.verify)
