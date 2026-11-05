"""共同成分比分似然、胜平负边际和逐日预测复核。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.stats import skellam
from scripts.research_change_shared_goal_component import (
    rates, score_log_probability, fit_predict, GRID)
from scripts.verify_change_joint_markets import read, verify_round


def scalar_poisson(lam, n):
    if lam == 0:
        return float(n == 0)
    return math.exp(-lam)*lam**n/math.factorial(n)


def run(root, output):
    root, output = Path(root).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    source = root/"change_direction_round39_2026-10-31"
    features = read(source/"features.json")
    checks = 0
    for r in features:
        gh, ga = r["goals"]
        for fraction in GRID:
            h, a, common = rates(r, fraction)
            mass = sum(scalar_poisson(h, gh-k)*scalar_poisson(a, ga-k)*
                       scalar_poisson(common, k) for k in range(min(gh, ga)+1))
            np.testing.assert_allclose(math.log(mass), score_log_probability(r, fraction),
                                       atol=1e-11)
            checks += 1
    for r in features[::29]:
        for fraction in GRID:
            h, a, _ = rates(r, fraction)
            hp = [scalar_poisson(h, n) for n in range(81)]
            ap = [scalar_poisson(a, n) for n in range(81)]
            p = [sum(hp[i]*ap[j] for i in range(81) for j in range(81) if i > j),
                 sum(hp[i]*ap[i] for i in range(81)),
                 sum(hp[i]*ap[j] for i in range(81) for j in range(81) if i < j)]
            np.testing.assert_allclose(p, [skellam.sf(0, h, a), skellam.pmf(0, h, a),
                                          skellam.cdf(-1, h, a)], atol=1e-12)
    result = {"status": "PASS", "scope": "postmatch_refetch_research",
              "independent_score_likelihood_checks": checks,
              "round40": verify_round(root/"change_direction_round40_2026-10-31",
                                      fit_predict, source),
              "notes": "Independent scalar likelihood; fitting replay uses existing fitting function.",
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
