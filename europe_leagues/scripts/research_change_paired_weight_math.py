"""第117轮主客合成优势风险；真实比赛配对，固定四权重。"""
import argparse
import hashlib
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import lsq_linear
from scripts.research_change_three_seasons import load, save

RIDGE = 16.
PRIOR = .5


def paired_cells(cells):
    pairs = {}
    for cell in cells:
        identity, side = cell["id"], cell["side"]
        assert side in (0, 1) and side not in pairs.setdefault(identity, {})
        assert all(len(cell[k]) == 4 for k in ("target", "trend", "mean"))
        pairs[identity][side] = cell
    assert all(set(pair) == {0, 1} for pair in pairs.values())
    return [pairs[identity] for identity in sorted(pairs)]


def design(cells, process):
    pairs = paired_cells(cells)
    attack, defense = 2*process, 2*process+1
    ds, es = [], []
    for pair in pairs:
        home, away = pair[0], pair[1]
        d = [(home["trend"][attack]-home["mean"][attack]-
              away["trend"][attack]+away["mean"][attack])/2,
             (away["trend"][defense]-away["mean"][defense]-
              home["trend"][defense]+home["mean"][defense])/2]
        e = (home["target"][attack]-home["mean"][attack]-
             away["target"][attack]+away["mean"][attack]+
             away["target"][defense]-away["mean"][defense]-
             home["target"][defense]+home["mean"][defense])/2
        ds.append(d)
        es.append(e)
    matrix = np.asarray(ds, dtype=float).reshape(-1, 2)
    residual = np.asarray(es, dtype=float)
    assert np.isfinite(matrix).all() and np.isfinite(residual).all()
    return matrix, residual


def solve(matrix, residual):
    a = matrix.T@matrix+RIDGE*np.eye(2)
    b = matrix.T@residual+RIDGE*PRIOR*np.ones(2)
    assert np.linalg.eigvalsh(a).min() >= RIDGE-1e-10
    candidates = []
    interior = np.linalg.solve(a, b)
    if np.all((interior >= 0)&(interior <= 1)):
        candidates.append(interior)
    for fixed in (0, 1):
        free = 1-fixed
        for boundary in (0., 1.):
            candidate = np.zeros(2)
            candidate[fixed] = boundary
            candidate[free] = np.clip((b[free]-a[free, fixed]*boundary)/a[free, free], 0., 1.)
            candidates.append(candidate)
    def loss(w):
        errors = residual-matrix@w
        return float(errors@errors+RIDGE*np.sum((w-PRIOR)**2))
    return min(candidates, key=loss).tolist()


def fit_weights(cells):
    return [w for process in (0, 1) for w in solve(*design(cells, process))]


def verify_weights(cells, weights):
    assert len(weights) == 4
    pairs = paired_cells(cells)
    checks = {"independent_paired_optima": 0, "independent_paired_gradients": 0,
              "independent_home_away_weight_invariance": 0}
    for process in (0, 1):
        matrix, residual = design(cells, process)
        w = np.asarray(weights[2*process:2*process+2])
        # Reconstruct each pair independently from side-specific scalar errors.
        independent_d, independent_e = [], []
        for pair in pairs:
            direction, error = [], []
            for channel in (2*process, 2*process+1):
                h, a = pair[0], pair[1]
                direction.append((float(h["trend"][channel])-float(h["mean"][channel]))-
                                 (float(a["trend"][channel])-float(a["mean"][channel])))
                error.append((float(h["target"][channel])-float(h["mean"][channel]))-
                             (float(a["target"][channel])-float(a["mean"][channel])))
            independent_d.append([direction[0]/2, -direction[1]/2])
            independent_e.append((error[0]-error[1])/2)
        np.testing.assert_allclose(matrix, np.asarray(independent_d).reshape(-1, 2),
                                   atol=1e-12, rtol=0)
        np.testing.assert_allclose(residual, independent_e, atol=1e-12, rtol=0)
        # Independent bounded least squares uses the explicit ridge observations.
        other = lsq_linear(np.vstack((matrix, 4*np.eye(2))),
                           np.r_[residual, [2., 2.]], bounds=(0., 1.),
                           method="bvls", tol=1e-12, max_iter=100)
        assert other.success
        np.testing.assert_allclose(w, other.x, atol=1e-9, rtol=0)
        def scalar_loss(value):
            return math.fsum((e-math.fsum(d[j]*float(value[j]) for j in (0, 1)))**2
                             for d, e in zip(independent_d, independent_e))+16*math.fsum(
                                 (float(v)-.5)**2 for v in value)
        gradient = [math.fsum(-2*d[j]*(e-math.fsum(d[k]*float(w[k]) for k in (0, 1)))
                             for d, e in zip(independent_d, independent_e))+32*(float(w[j])-.5)
                    for j in (0, 1)]
        for j in (0, 1):
            assert 0 <= w[j] <= 1
            assert ((0 < w[j] < 1 and abs(gradient[j]) < 1e-8) or
                    (w[j] == 0 and gradient[j] >= -1e-8) or
                    (w[j] == 1 and gradient[j] <= 1e-8))
            hi, lo = w.copy(), w.copy()
            hi[j] += 1e-5
            lo[j] -= 1e-5
            finite = (scalar_loss(hi)-scalar_loss(lo))/2e-5
            assert abs(finite-gradient[j]) < 1e-7
            checks["independent_paired_gradients"] += 1
        assert abs(scalar_loss(w)-scalar_loss(other.x)) < 1e-9
        np.testing.assert_array_equal(w, solve(-matrix, -residual))
        checks["independent_home_away_weight_invariance"] += 1
        checks["independent_paired_optima"] += 1
    return checks


def execute(workspace, output):
    assert output.parent.is_dir() and not output.exists()
    parent = workspace/"change_direction_round114_2026-10-31"
    hashes = load(parent/"source_hashes.json")
    paths = (parent/"causal_history.json",
             workspace/"change_direction_recovered_history_2026-10-31/raw.json",
             workspace/"change_direction_round117_preregistration_2026-11-01.md",
             Path(__file__).resolve())
    for p in paths:
        hashes[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
    raw = {r["id"]: r for r in load(paths[1])}
    months = load(paths[0])["monthly_mixture_weights"]
    checks, result = {}, []
    assert len(months) == 111 and fit_weights([]) == [.5]*4
    for month in months:
        cells = month["cells"]
        pairs = paired_cells(cells)
        assert len(pairs) == month["matches"]
        assert {c["id"] for c in cells} == set(month["training_ids"])
        for cell in cells:
            r = raw[cell["id"]]
            assert r["league"] == month["league"] and r["date"] < month["month"]
        weights = fit_weights(cells)
        for field, count in verify_weights(cells, weights).items():
            checks[field] = checks.get(field, 0)+count
        result.append({"league": month["league"], "month": month["month"],
                       "weights": weights, "matches": len(pairs)})
    assert checks == {"independent_paired_optima": 222,
                      "independent_paired_gradients": 444,
                      "independent_home_away_weight_invariance": 222}
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
    save(output, {"status": "PASS_PAIRED_WEIGHT_MATH_ONLY", "months": 111,
                  "checks": checks, "weights": result, "source_hashes": hashes,
                  "production_activation": False, "goal_achieved": False,
                  "scope": "Frozen114 learning cells only; no raw rebuild, future probe or Top1 claim."})
    print("PAIRED_WEIGHT_MATH_PASS", checks, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve())
