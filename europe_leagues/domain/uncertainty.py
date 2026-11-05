"""按比赛日/轮次整块重抽样；区间描述参数估计，不等同赛果概率。"""
from collections import defaultdict
import math
import random

from storage.revisions import digest


def time_block_interval(rows, *, block_key="match_date", repetitions=1000, confidence=.95, seed=0):
    if not isinstance(repetitions, int) or not 200 <= repetitions <= 10000 or not .5 < confidence < 1:
        raise ValueError("block_interval_policy_invalid")
    blocks = defaultdict(list)
    for row in rows:
        value, weight = row.get("value"), row.get("weight", 1.0)
        if (not row.get(block_key) or isinstance(value, bool) or isinstance(weight, bool)
                or not isinstance(value, (int, float)) or not math.isfinite(value)
                or not isinstance(weight, (int, float)) or not math.isfinite(weight) or weight < 0):
            raise ValueError("block_interval_sample_invalid")
        if weight:
            blocks[str(row[block_key])].append((value, weight))
    block_values = [blocks[key] for key in sorted(blocks)]
    if len(block_values) < 2:
        return {"available": False, "reason": "insufficient_time_blocks",
                "block_count": len(block_values), "method": "time_block_percentile"}

    def mean(selected):
        numerator = sum(value * weight for block in selected for value, weight in block)
        denominator = sum(weight for block in selected for _, weight in block)
        return numerator / denominator

    generator = random.Random(digest([seed, block_key, sorted(blocks)]))
    estimates = sorted(mean([generator.choice(block_values) for _ in block_values])
                       for _ in range(repetitions))
    alpha = (1 - confidence) / 2
    return {"available": True, "lower": estimates[int(alpha * (repetitions - 1))],
            "upper": estimates[int((1 - alpha) * (repetitions - 1))],
            "estimate": mean(block_values), "block_count": len(block_values),
            "method": "time_block_percentile", "confidence": confidence,
            "repetitions": repetitions, "qualification": "descriptive_only"}


def paired_validation_intervals(rows, *, league, cutoff_date, as_of, repetitions=1000):
    from domain.evidence_records import evidence_eligible
    from domain.prediction_evidence import probabilities
    measures = {name: [] for name in ("nll_delta", "brier_delta", "hit_delta", "draw_fp_delta",
                                      "draw_fn_delta", "correct_win_loss_harmed")}
    excluded = defaultdict(int)
    for row in rows:
        if row.get("league") != league or not evidence_eligible(row, as_of=as_of, cutoff_date=cutoff_date):
            excluded["league_or_time_unqualified"] += 1
            continue
        baseline, candidate = probabilities(row.get("baseline")), probabilities(row.get("candidate"))
        outcome = row.get("actual")
        if baseline is None or candidate is None or outcome not in ("home", "draw", "away"):
            excluded["pair_or_label_missing"] += 1
            continue
        actual = ("home", "draw", "away").index(outcome)
        before, after = max(range(3), key=baseline.__getitem__), max(range(3), key=candidate.__getitem__)
        changes = {
            "nll_delta": -math.log(max(candidate[actual], 1e-15)) + math.log(max(baseline[actual], 1e-15)),
            "brier_delta": sum((candidate[i] - int(i == actual)) ** 2 -
                               (baseline[i] - int(i == actual)) ** 2 for i in range(3)),
            "hit_delta": int(after == actual) - int(before == actual),
            "draw_fp_delta": int(after == 1 and actual != 1) - int(before == 1 and actual != 1),
            "draw_fn_delta": int(after != 1 and actual == 1) - int(before != 1 and actual == 1),
            "correct_win_loss_harmed": int(before == actual and actual != 1 and after != actual)}
        for name, value in changes.items():
            measures[name].append({"match_date": row["match_date"], "value": value})
    return {"league": league, "cutoff_exclusive": cutoff_date,
            "paired_count": len(measures["hit_delta"]), "excluded": dict(excluded),
            "intervals": {name: time_block_interval(values, repetitions=repetitions)
                          for name, values in measures.items()}, "deployment_authorized": False}
