"""第156轮新目标函数的独立标量验收；不代表模型或全链已验收。"""
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research.research_market_support_core import optimum, choose

WORK = ROOT.parent


def head(p, h):
    return p[1] if h == 0 else p[0]/math.fsum((p[0], p[2]))


def probability(p, h):
    return [(1-p)*.6, p, (1-p)*.4] if h == 0 else [.7*p, .3, .7*(1-p)]


def scalar(rows, pp, h):
    indices = [i for i, r in enumerate(rows) if h == 0 or r["label"] != 1]
    pairs = [(r, p) for i, (r, p) in enumerate(zip(rows, pp)) if i in indices]
    n_current = sum(r["season"] == "2026" for r, _ in pairs)
    rho = 1/(n_current+8)
    weights = [.25 if r["season"] == "2025" else 1. for r, _ in pairs]
    total = math.fsum(weights)
    base = [head(r["arms"]["market"], h) for r, _ in pairs]
    delta = [head(p, h)-a for (_, p), a in zip(pairs, base)]
    labels = [r["label"] == (1 if h == 0 else 0) for r, _ in pairs]

    def value(alpha):
        nll = math.fsum(-w*(math.log(a+alpha*d) if y else math.log1p(-a-alpha*d))
                        for w, a, d, y in zip(weights, base, delta, labels))/total
        return nll, nll+rho*alpha*alpha

    def derivative(alpha):
        return math.fsum(w*d*((a+alpha*d)-y)/((a+alpha*d)*(1-a-alpha*d))
                         for w, a, d, y in zip(weights, base, delta, labels))/total+2*rho*alpha

    if derivative(0) >= 0:
        alpha = 0.
    elif derivative(1) <= 0:
        alpha = 1.
    else:
        left, right = 0., 1.
        for _ in range(80):
            mid = (left+right)/2
            if derivative(mid) < 0:
                left = mid
            else:
                right = mid
        alpha = (left+right)/2
    return alpha, value, derivative, rho, n_current, total


def reject(call):
    try:
        call()
    except AssertionError:
        return 1
    raise AssertionError("invalid_input_accepted")


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def execute():
    output = WORK / "change_direction_round156_arithmetic_preflight_2026-11-01.json"
    assert not output.exists()
    paths = [
        Path(__file__).resolve(), ROOT / "scripts/research/research_market_support_core.py",
        ROOT / "scripts/research/research_market_recent_core.py",
        ROOT / "scripts/research/research_market_separate_core.py",
        WORK / "change_direction_round156_preregistration_2026-11-01.md"]
    hashes = {str(p): digest(p) for p in paths}
    controls, exclusions, invalid, ordering, rho_counts = [], 0, 0, 0, 0
    for h in (0, 1):
        for current in (0, 6, 12, 24):
            for scenario, base, candidate, label in (
                ("interior", .1, .9, None), ("zero_delta", .3, .3, None),
                ("zero_boundary", .3, .8, 2), ("one_boundary", .01, .03, 1 if h == 0 else 0),
                ("reverse_delta", .9, .1, None), ("near_equal", .3, .3000001, None)):
                rows = [{
                    "id": str(i), "season": "2025" if i < 24 else "2026",
                    "label": i % 3 if label is None else label,
                    "arms": {"market": probability(base, h)}} for i in range(24+current)]
                pp = [probability(candidate, h) for _ in rows]
                q = optimum(rows, pp, h)
                alpha, value, derivative, rho, count, total = scalar(rows, pp, h)
                nll, objective = value(q["lambda"])
                error = abs(q["lambda"]-alpha)
                assert error < 1e-10 and abs(q["binary_nll"]-nll) < 1e-12
                assert abs(q["penalized_objective"]-objective) < 1e-12
                assert q["rho"] == rho and q["current_supervision_rows"] == count
                assert q["effective_weight"] == total
                assert abs(q["derivative_zero"]-derivative(0)) < 1e-12
                assert abs(q["derivative_one"]-derivative(1)) < 1e-12
                assert objective <= min(value(k/100)[1] for k in range(101))+1e-12
                if scenario in ("zero_delta", "zero_boundary"):
                    assert q["lambda"] == 0
                if scenario == "one_boundary":
                    assert q["lambda"] == 1
                changed = [{**r, "label": (r["label"]+1) % 3} for r in rows]
                if h == 0:
                    assert optimum(changed, pp, h)["rho"] == rho
                    rho_counts += 1
                if h == 1:
                    additional = [{"id": "excluded", "season": "2026", "label": 1,
                                   "arms": {"market": [.01, .98, .01]}}]
                    assert optimum(rows+additional, pp+[[.8, .1, .1]], h) == q
                    exclusions += 1
                controls.append({"head": h, "current_rows_input": current,
                                 "scenario": scenario, "scalar_error": error, **q})
        rows = [{"season": "2025", "label": i % 3, "arms": {"market": probability(.2, h)}}
                for i in range(24)]
        pp = [probability(.7, h) for _ in rows]
        invalid += reject(lambda: optimum([{**rows[0], "season": "2030"}], pp[:1], h))
        invalid += reject(lambda: optimum([{**rows[0], "label": 99}], pp[:1], h))
        invalid += reject(lambda: optimum(rows, pp[:-1], h))
        fixtures = [
            {"steps": 10, "shrink": {"penalized_objective": 1., "lambda": .5}},
            {"steps": 5, "shrink": {"penalized_objective": 1., "lambda": .8}},
            {"steps": 5, "shrink": {"penalized_objective": 1., "lambda": .2}}]
        assert choose(fixtures) == fixtures[2]
        ordering += 1
    assert len(controls) == 48 and exclusions == rho_counts == 24
    assert invalid == 6 and ordering == 2
    assert hashes == {str(p): digest(p) for p in paths}
    result = {
        "status": "PASS_SUPPORT_PENALTY_ARITHMETIC_ONLY_NO_FIT", "no_real_model_fit": True,
        "controls": controls, "independent_scalar_and_grid_controls": len(controls),
        "conditional_draw_exclusion_controls": exclusions, "label_independent_rho_controls": rho_counts,
        "negative_input_controls": invalid, "tie_order_controls": ordering,
        "max_scalar_error": max(q["scalar_error"] for q in controls),
        "source_hashes": hashes, "production_activation": False,
        "scope": "optimizer_only_not_temporal_window_or_full_model_acceptance"}
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print("SUPPORT156_ARITHMETIC_PASS", len(controls), exclusions, invalid,
          result["max_scalar_error"], flush=True)


if __name__ == "__main__":
    execute()
