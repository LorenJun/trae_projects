"""Independent scalar predictions, metrics, dependency and source audit."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research.research_joint_top1_utility import design, loss, SPECS


def load(p):
    return json.loads(p.read_text())


def scalar_probability(model, row, native):
    v = [(v-m)/s for v, m, s in zip(
        design(row, native), model["mean"], model["scale"])]
    if "components" in model:
        centered = [a-b for a, b in zip(v, model["pca_mean"])]
        pcs = [math.fsum(a*b for a, b in zip(centered, component))
               for component in model["components"]]
        v = [(a-b)/c for a, b, c in zip(pcs, model["pc_mean"], model["pc_scale"])]
    x = [1.]+v
    z = [math.log(row["arms"]["complete_chain"][k])+
         math.fsum(v*b[k] for v, b in zip(x, model["beta"])) for k in range(3)]
    ex = [math.exp(v-max(z)) for v in z]
    return [v/math.fsum(ex) for v in ex]


def run(work, preflight, reduced=False):
    source = work/"complete_chain_oof_2026-11-01"
    rows = load(source/"oof.json")
    raw = {r["id"]: r for r in rows}
    native = {r["id"]: r for r in load(source/"native_features.json")}
    out = work/("joint_reduced_utility_2026-11-02" if reduced else
                "joint_top1_utility_2026-11-02")
    if preflight:
        prior = [r for r in rows if r["eligible"] and r["league"] == "serie_a"][:65]
        w = np.array([.25 if r["season"] == "2025" else 1. for r in prior])
        X = np.array([design(r, native) for r in prior])
        means = np.average(X, axis=0, weights=w)
        scale = np.sqrt(np.average((X-means)**2, axis=0, weights=w))
        scale[scale == 0] = 1
        X = np.c_[np.ones(len(prior)), (X-means)/scale]
        y = np.array([r["label"] for r in prior])
        offset = np.log([r["arms"]["complete_chain"] for r in prior])
        checked = []
        for name, (temperature, ridge) in SPECS.items():
            beta = np.linspace(-.001, .001, X.shape[1]*3)
            args = X, offset, y, w/w.sum(), temperature, ridge
            actual, gradient = loss(beta, *args)
            b = beta.reshape(-1, 3)
            penalties = [.05]+[ridge]*(len(b)-1)
            terms = []
            for x, off, label in zip(X, offset, y):
                z = [v+math.fsum(xx*bb[k] for xx, bb in zip(x, b))
                     for k, v in enumerate(off)]
                ex = [math.exp(v-max(z)) for v in z]
                qt = [math.exp((v-max(z))/temperature) for v in z]
                terms.append(-qt[label]/math.fsum(qt)+
                             .2*(max(z)+math.log(math.fsum(ex))-z[label]))
            independent = math.fsum(ww*v for ww, v in zip(w/w.sum(), terms))+.5*math.fsum(
                p*v*v for p, bb in zip(penalties, b) for v in bb)
            assert abs(actual-independent) < 1e-11
            error = 0.
            for k in range(len(beta)):
                hi, lo = beta.copy(), beta.copy()
                hi[k] += 1e-6
                lo[k] -= 1e-6
                error = max(error, abs(
                    (loss(hi, *args)[0]-loss(lo, *args)[0])/2e-6-gradient[k]))
            assert error < 1e-6
            checked.append({"name": name, "real_rows": len(prior),
                            "coordinates": len(beta), "gradient_max_error": error})
        (out/"preflight_verification.json").write_text(json.dumps({
            "status": "PASS_REAL_DATA_SCALAR_GRADIENT", "checks": checked}, indent=2)+"\n")
        print("PASS_REAL_DATA_SCALAR_GRADIENT", checked, flush=True)
        return
    result = load(out/"predictions.json")
    assert len(result) == len({r["id"] for r in result}) == 1433
    assert load(out/"verification.json")["status"] == (
        "PASS_PRIOR_ONLY_REDUCED" if reduced else "PASS_PRIOR_DAY_UTILITY")
    index = {r["id"]: r for r in result}
    predictions_checked = 0
    for f in load(out/"folds.json"):
        for rid in f["training_ids"]+f["selection"].get("ids", []):
            assert raw[rid]["date"] < f["date"] and raw[rid]["league"] == f["league"]
        for rid in f.get("targets", f.get("target_ids", [])):
            for name, model in f.get("models", {}).items():
                p = scalar_probability(model, raw[rid], native)
                assert max(abs(a-b) for a, b in zip(p, index[rid]["arms"][name])) < 1e-10
                predictions_checked += 1
    targets = [r for r in result if r["reference_target"]]
    assert len(targets) == 258
    verified = {}
    for name in load(out/"summary.json")["current"]:
        cm = [[0]*3 for _ in range(3)]
        nll = brier = 0.
        for r in targets:
            p, y = r["arms"][name], r["label"]
            top = max(range(3), key=lambda k: p[k])
            cm[y][top] += 1
            nll -= math.log(p[y])
            brier += math.fsum((p[k]-int(y == k))**2 for k in range(3))
        m = {"hits": sum(cm[k][k] for k in range(3)), "nll": nll/258,
             "brier": brier/258, "confusion": cm}
        existing = load(out/"summary.json")["current"][name]
        assert m["hits"] == existing["hits"]
        assert abs(m["nll"]-existing["nll"]) < 1e-12
        assert abs(m["brier"]-existing["brier"]) < 1e-12
        verified[name] = m
    hashes = load(out/"source_hashes.json")
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == h
               for p, h in hashes.items())
    (out/"independent_verification.json").write_text(json.dumps({
        "status": "PASS_ALL_SCALAR_PROBABILITIES_METRICS", "rows": len(result),
        "targets": 258, "scalar_predictions": predictions_checked,
        "metrics": verified, "production_activation": False}, indent=2)+"\n")
    print("PASS_ALL_SCALAR_PROBABILITIES_METRICS", predictions_checked,
          verified, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--reduced", action="store_true")
    args = parser.parse_args()
    run(args.work.resolve(), args.preflight, args.reduced)
