"""赛后诊断固定候选概率凸包的方向可达性，不输出预测或学习权重。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import linprog
from scripts.research_change_three_seasons import load, save

BASES = ["round13_best", "shots", "roster", "compact", "graph"]
POOLS = {"five_bases": BASES,
         "five_bases_market_incumbent": BASES+["market", "gate_ridge3.0"]}
TOLERANCE = 1e-8


def solve(probabilities, label):
    probabilities = np.array(probabilities)
    assert probabilities.shape[1] == 3 and (probabilities > 0).all()
    np.testing.assert_allclose(probabilities.sum(axis=1), 1., atol=1e-12, rtol=0)
    count = len(probabilities)
    other = [c for c in range(3) if c != label]
    A = np.array([np.r_[probabilities[:, c]-probabilities[:, label], 1.]
                  for c in other])
    b = np.zeros(2)
    result = linprog(np.r_[np.zeros(count), -1.], A_ub=A, b_ub=b,
        A_eq=[np.r_[np.ones(count), 0.]], b_eq=[1.],
        bounds=[(0., 1.)]*count+[(None, None)], method="highs",
        options={"primal_feasibility_tolerance": 1e-9,
                 "dual_feasibility_tolerance": 1e-9})
    assert result.success, result.message
    w, margin = result.x[:-1], float(result.x[-1])
    probability = np.array([sum(float(weight)*float(p[c])
        for weight, p in zip(w, probabilities)) for c in range(3)])
    np.testing.assert_allclose(probability, w@probabilities, atol=1e-12, rtol=0)
    assert abs(w.sum()-1.) < 1e-8 and w.min() >= -1e-8
    assert max(A@result.x) < 1e-8
    # A simplex upper bound plus minimax competitor weights gives an independent dual bound.
    dual_weights = -result.ineqlin.marginals
    assert dual_weights.min() >= -1e-8 and abs(dual_weights.sum()-1) < 1e-8
    dual_bound = max(sum(float(a)*(float(p[label])-float(p[c]))
                        for a, c in zip(dual_weights, other)) for p in probabilities)
    assert abs(margin-dual_bound) < 1e-8
    return margin, probability, float(abs(margin-dual_bound))


def diagnose(source, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    for path, digest in load(source/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    rows = load(source/"predictions.json")
    assert len(rows) == len({r["id"] for r in rows}) == 258
    output, max_dual_error = {}, 0.
    for name, pool in POOLS.items():
        details = []
        reachable = np.zeros(3, dtype=int)
        candidate_correct = 0
        by_league = {}
        for r in rows:
            ps = [r["arms"][arm] for arm in pool]
            margin, p, dual_error = solve(ps, r["label"])
            max_dual_error = max(max_dual_error, dual_error)
            attainable = margin >= -TOLERANCE
            any_correct = any(np.argmax(q) == r["label"] for q in ps)
            candidate_correct += int(any_correct)
            reachable[r["label"]] += int(attainable)
            league = by_league.setdefault(r["league"], {"samples": 0, "reachable": 0,
                                                        "any_candidate_correct": 0})
            league["samples"] += 1
            league["reachable"] += int(attainable)
            league["any_candidate_correct"] += int(any_correct)
            details.append({"id": r["id"], "league": r["league"], "actual_label": r["label"],
                "max_min_class_margin": margin, "inclusive_reachable": attainable,
                "any_candidate_correct": any_correct})
        output[name] = {"candidates": pool, "any_candidate_correct": candidate_correct,
            "relaxed_convex_hull_reachable": int(reachable.sum()),
            "reachable_by_class": reachable.tolist(), "by_league": by_league, "details": details}
    assert output["five_bases"]["any_candidate_correct"] == load(
        source/"candidate_error_overlap.json")["at_least_one_candidate_correct"]
    save(receipt, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY", "full_market_denominator": 258,
        "oracle_uses_target_labels": True, "not_predictive_accuracy": True,
        "not_production_activation": True, "convex_weights_may_vary_freely_by_target": True,
        "inclusive_margin_tolerance": TOLERANCE, "linear_programs": len(rows)*len(POOLS),
        "independent_scalar_and_dual_checks": len(rows)*len(POOLS),
        "max_primal_dual_error": max_dual_error, "pools": output,
        "scope_limit": "Only these fixed candidate probabilities; not an information bound for all models.",
        "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (
            source/"predictions.json", source/"candidate_error_overlap.json", Path(__file__))}})
    print({name: {k: v[k] for k in ("any_candidate_correct", "relaxed_convex_hull_reachable",
                                    "reachable_by_class")} for name, v in output.items()}, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--receipt", required=True)
    a = p.parse_args()
    diagnose(Path(a.source).resolve(), Path(a.receipt).resolve())
