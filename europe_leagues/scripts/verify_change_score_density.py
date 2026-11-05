"""以独立标量泊松、桶定义及加权计数复核第41轮全部预测。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import numpy as np


def read(p):
    return json.loads(p.read_text())


def run(root, output):
    source = root/"change_direction_round39_2026-10-31"
    result_dir = root/"change_direction_round41_2026-10-31"
    features = read(source/"features.json")
    rows = read(result_dir/"predictions.json")
    folds = read(result_dir/"folds.json")
    specs = read(result_dir/"policy.json")["specs"]
    bins = {s: [] for s in ("absolute", "signed", "pace_draw", "joint")}
    for home in range(81):
        for away in range(81):
            gap, total = home-away, home+away
            bins["absolute"].append(min(abs(gap), 5))
            bins["signed"].append(max(-5, min(gap, 5))+5)
            bins["pace_draw"].append(min(total, 7)*2+int(gap == 0))
            bins["joint"].append(min(total, 7)*6+min(abs(gap), 5))
    bins = {k: np.array(v) for k, v in bins.items()}
    expected, masses, observed = {}, {}, {}
    masks = [np.array([h > a for h in range(81) for a in range(81)]),
             np.array([h == a for h in range(81) for a in range(81)]),
             np.array([h < a for h in range(81) for a in range(81)])]
    for r in features:
        h, a = r["priced_features"][:2]
        hp = np.array([math.exp(-h)*h**n/math.factorial(n) for n in range(81)])
        ap = np.array([math.exp(-a)*a**n/math.factorial(n) for n in range(81)])
        mass = np.outer(hp, ap).ravel()
        mass /= mass.sum()
        masses[r["id"]] = mass
        expected[r["id"]] = {s: np.bincount(b, weights=mass, minlength=b.max()+1)
                              for s, b in bins.items()}
        gh, ga = r["goals"]
        observed[r["id"]] = {s: b[81*gh+ga] for s, b in bins.items()}
    fi, ri = {r["id"]: r for r in features}, {r["id"]: r for r in rows}
    checks = 0
    for fold in folds:
        past = [r for r in features if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert {r["id"] for r in past} == set(fold["training_ids"])
        targets = [r for r in rows if r["league"] == fold["league"] and r["date"] == fold["date"]]
        for name, (scope, prior) in specs.items():
            size = bins[scope].max()+1
            actual, neutral = np.zeros(size), np.zeros(size)
            for r in past:
                w = .25 if r["season"] == "2025" else 1.
                actual[observed[r["id"]][scope]] += w
                neutral += w*expected[r["id"]][scope]
            correction = np.minimum(2., np.maximum(.5, (actual+prior)/(neutral+prior)))
            for r in targets:
                q = masses[r["id"]]*correction[bins[scope]]
                q /= q.sum()
                p = [q[m].sum() for m in masks]
                np.testing.assert_allclose(p, ri[r["id"]]["arms"][name], atol=1e-11, rtol=0)
                checks += 1
    assert len(ri) == 258 and checks == 258*8
    output.write_text(json.dumps({"status": "PASS", "independent_density_predictions": checks,
        "feature_rows": len(fi), "folds": len(folds),
        "scope": "postmatch_refetch_research", "untouched_holdout": False,
        "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in
            (source/"features.json", result_dir/"predictions.json", Path(__file__))}}, indent=2))
    print("PASS", checks, "independent density predictions", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(Path(a.root).resolve(), Path(a.output).resolve())
