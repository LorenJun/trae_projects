"""排序目标梯度、公司报价标量及完整逐日预测复核。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import check_grad
from scripts.research_change_market_rank_objective import objective, fit_predict as rank
from scripts.research_change_market_residual import snapshot_index
from scripts.verify_change_joint_markets import read, verify_round, check_hashes


def quantile(values, q):
    values = sorted(values)
    if not values:
        return float("nan")
    position = q*(len(values)-1)
    lower, upper = math.floor(position), math.ceil(position)
    return values[lower]+(values[upper]-values[lower])*(position-lower)


def verify_companies(path):
    check_hashes(path/"source_hashes.json")
    archives = [Path(p) for p in read(path/"source_hashes.json") if p.endswith(".gz")]
    assert len(archives) == 1
    indexed = snapshot_index(archives[0])
    rows = read(path/"features.json")
    receipts = {r["id"]: r for r in read(path/"company_receipts.json")}
    base = {r["id"]: r for r in read(path.parent/"change_direction_round32_2026-10-31/features.json")}
    for r in rows:
        evidence = r["market_evidence"]
        snapshot = read(evidence["path"]) if "path" in evidence else indexed[
            evidence["canonical_snapshot_sha256"]]
        grouped = {}
        for c in snapshot["欧赔"].get("companies") or []:
            name = str(c.get("company") or "")
            if not name or any(k in name for k in ("均", "平均", "最大", "最小")):
                continue
            blocks = [[(c.get(block) or {}).get(k) for k in ("home", "draw", "away")]
                      for block in ("final", "initial")]
            valid = [all(isinstance(v, (int, float)) and math.isfinite(v) and v > 1
                         for v in b) for b in blocks]
            if valid[0]:
                grouped.setdefault(name, []).append((blocks[0], blocks[1] if valid[1] else None))
        accepted = {name: values[0] for name, values in grouped.items()
                    if all(v == values[0] for v in values)}
        info = receipts[r["id"]]
        assert [q["label"] for q in info["accepted"]] == sorted(accepted)
        assert info["conflicting_labels"] == sorted(set(grouped)-set(accepted))
        finals, changes, margins = [], [], []
        for q in info["accepted"]:
            odds, old = accepted[q["label"]]
            assert q["final_odds"] == odds and q["initial_odds"] == old
            inv = [1/v for v in odds]
            p = [v/sum(inv) for v in inv]
            np.testing.assert_allclose(p, q["probabilities"], atol=1e-12)
            finals.append(p)
            margins.append(sum(inv)-1)
            if old is None:
                assert q["change"] is None
            else:
                inv_old = [1/v for v in old]
                delta = [v-u/sum(inv_old) for v, u in zip(p, inv_old)]
                np.testing.assert_allclose(delta, q["change"], atol=1e-12)
                changes.append(delta)
        vector = []
        for values in (finals, changes):
            vector += [quantile([v[c] for v in values], q) for q in (.1, .5, .9) for c in range(3)]
        if finals:
            winners = [max(range(3), key=lambda c: p[c]) for p in finals]
            vector += [winners.count(c)/len(finals) for c in range(3)]
            vector += [sum(p[1] > p[c] for p in finals)/len(finals) for c in (0, 2)]
            vector += [quantile(margins, q) for q in (.1, .5, .9)]
        else:
            vector += [float("nan")]*8
        if changes:
            vector += [sum(v[c] > .005 for v in changes)/len(changes) for c in range(3)]
            vector += [sum(v[c] < -.005 for v in changes)/len(changes) for c in range(3)]
        else:
            vector += [float("nan")]*6
        vector += [min(len(finals), 50)/50, len(changes)/max(len(finals), 1)]
        np.testing.assert_allclose(vector, r["company_features"], equal_nan=True, atol=1e-12)
        np.testing.assert_allclose(r["market_features"], base[r["id"]]["market_features"]+vector,
                                   equal_nan=True, atol=1e-12)
        for k, v in base[r["id"]].items():
            if k != "market_features":
                np.testing.assert_equal(r[k], v)
    return {"rows": len(rows), "company_scalar_reconstruction": "PASS"}


def run(root, output):
    root, output = Path(root).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    rng = np.random.default_rng(731)
    X = np.c_[np.ones(21), rng.normal(size=(21, 5))]
    offset, y = rng.normal(size=(21, 3)), rng.integers(0, 3, 21)
    w, beta = np.ones(21)/21, rng.normal(size=18)*.1
    errors = []
    for temperature in (.15, .35):
        for ridge in (.1, 1.):
            args = (X, offset, y, w, temperature, ridge)
            error = check_grad(lambda b: objective(b, *args)[0],
                               lambda b: objective(b, *args)[1], beta)
            assert error < 1e-6
            errors.append(float(error))
    result = {"status": "PASS", "scope": "postmatch_refetch_research",
              "gradient_errors": errors,
              "round37": verify_round(root/"change_direction_round37_2026-10-31",
                                      rank, root/"change_direction_round32_2026-10-31"),
              "company_scalars": verify_companies(root/"change_direction_round38_2026-10-31"),
              "round38": verify_round(root/"change_direction_round38_2026-10-31"),
              "notes": "Company arithmetic independent; training refits reuse fit functions.",
              "verification_source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in (Path(__file__), ROOT/"scripts/verify_change_joint_markets.py")}}
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.root, a.output)
