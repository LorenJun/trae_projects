"""核模型加入固定候选池后的赛后凸包覆盖诊断，不训练逐场权重。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.diagnose_change_candidate_hull import solve, TOLERANCE, BASES
from scripts.research_change_three_seasons import load, save


def execute(incumbent, extension, extension_receipt, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    assert load(extension_receipt)["status"] == "PASS"
    for source in (incumbent, extension):
        for p, digest in load(source/"source_hashes.json").items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    before, added = load(incumbent/"predictions.json"), load(extension/"predictions.json")
    ix = {r["id"]: r for r in added}
    assert len(before) == len(ix) == len(added) == 258
    assert {r["id"] for r in before} == set(ix)
    old_names = BASES+["market", "gate_ridge3.0"]
    new_names = ["spectral_df10", "spectral_df30"]
    pools, max_error = {}, 0.
    for name, names in (("original_seven", old_names), ("seven_plus_spectral", old_names+new_names)):
        details, by_league = [], {}
        by_class = [0, 0, 0]
        any_correct = 0
        for r in before:
            n = ix[r["id"]]
            assert all(r[k] == n[k] for k in ("date", "league", "label", "goals", "home", "away"))
            ps = [r["arms"][a] if a in old_names else n["arms"][a] for a in names]
            margin, _, error = solve(ps, r["label"])
            reachable = margin >= -TOLERANCE
            single = any(int(np.argmax(p)) == r["label"] for p in ps)
            by_class[r["label"]] += int(reachable)
            any_correct += int(single)
            group = by_league.setdefault(r["league"], {"samples": 0, "reachable": 0})
            group["samples"] += 1
            group["reachable"] += int(reachable)
            details.append({"id": r["id"], "league": r["league"], "actual_label": r["label"],
                            "margin": margin, "inclusive_reachable": reachable,
                            "any_candidate_correct": single})
            max_error = max(max_error, error)
        pools[name] = {"candidates": names, "reachable": sum(by_class),
                       "reachable_by_class": by_class, "any_candidate_correct": any_correct,
                       "by_league": by_league, "details": details}
    old = {r["id"]: r["inclusive_reachable"] for r in pools["original_seven"]["details"]}
    newly_reachable = [r["id"] for r in pools["seven_plus_spectral"]["details"]
                       if r["inclusive_reachable"] and not old[r["id"]]]
    paths = [incumbent/"predictions.json", extension/"predictions.json", extension_receipt,
             Path(__file__), ROOT/"scripts/diagnose_change_candidate_hull.py"]
    save(receipt, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY", "full_market_denominator": 258,
        "linear_programs": 516, "independent_scalar_dual_checks": 516, "max_dual_error": max_error,
        "oracle_uses_target_labels": True, "not_predictive_accuracy": True,
        "no_oracle_weights_saved": True, "production_activation": False,
        "scope": "these_fixed_nine_forecasts_only", "pools": pools,
        "newly_reachable_ids_diagnostic_only": newly_reachable,
        "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}})
    print({name: {k: pool[k] for k in ("reachable", "reachable_by_class", "any_candidate_correct")}
           for name, pool in pools.items()}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("incumbent", "extension", "extension-receipt", "receipt"):
        parser.add_argument("--"+name, required=True)
    args = parser.parse_args()
    execute(*[Path(v).resolve() for v in (
        args.incumbent, args.extension, args.extension_receipt, args.receipt)])
