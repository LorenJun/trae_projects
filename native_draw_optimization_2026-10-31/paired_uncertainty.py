"""同场方向配对及北京日成组重采样；仅描述不调参、不改验收门。"""
from collections import defaultdict
import json
import math
from pathlib import Path
import random

ROOT = Path(__file__).resolve().parent
ROWS = [r for r in json.loads((ROOT / "completed/predictions.json").read_text())
        if r["market_binding"]["passed"]]
RESULT = {"seed": 20261031, "bootstrap_draws": 5000,
          "resampling_unit": "entire_beijing_match_day_all_leagues",
          "not_independent_holdout": True, "arms": {}}
for arm in ("fusion", "features", "poisson", "dc", "full"):
    grouped = defaultdict(list)
    better, worse = 0, 0
    for row in ROWS:
        p, base, y = row["arms"][arm]["prob"], row["arms"]["baseline"]["prob"], row["label"]
        hit = int(max(range(3), key=lambda i: p[i]) == y)
        baseline_hit = int(max(range(3), key=lambda i: base[i]) == y)
        better += hit > baseline_hit
        worse += hit < baseline_hit
        nll = -math.log(p[y]) + math.log(base[y])
        brier = sum((p[i]-int(i == y))**2 - (base[i]-int(i == y))**2 for i in range(3))
        grouped[row["date"]].append((hit - baseline_hit, nll, brier))
    totals = [(len(values), [sum(r[j] for r in values) for j in range(3)])
              for values in grouped.values()]
    rng, sampled = random.Random(20261031), [[], [], []]
    for _ in range(5000):
        groups = rng.choices(totals, k=len(totals))
        n = sum(count for count, _ in groups)
        for j in range(3):
            sampled[j].append(sum(values[j] for _, values in groups) / n)
    intervals = {}
    for j, name in enumerate(("accuracy_delta", "nll_delta", "brier_delta")):
        ordered = sorted(sampled[j])
        intervals[name] = [ordered[124], ordered[4874]]
    discordant = better + worse
    mcnemar = min(1., 2 * sum(math.comb(discordant, k) / 2**discordant
                             for k in range(min(better, worse)+1))) if discordant else 1.
    RESULT["arms"][arm] = {"corrected_baseline_errors": better,
                          "lost_baseline_hits": worse, "exact_mcnemar_p": mcnemar,
                          "day_cluster_percentile95": intervals}
RESULT["beijing_days"] = len({row["date"] for row in ROWS})
(ROOT / "completed/paired_uncertainty.json").write_text(json.dumps(RESULT, indent=2) + "\n")
print(json.dumps(RESULT, indent=2))
