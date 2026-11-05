"""固定小步对数池回收真实盘口；仅以前序联赛日表现决定是否采用。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research.research_incumbent_residual import save, stats, changes

SPECS = {"market10": .1, "market25": .25, "market50": .5}
POLICY = {"baseline":"actual_round94_best", "specs":SPECS,
          "formula":"normalized_exp((1-alpha)*log_baseline+alpha*log_actual_market)",
          "same_beijing_day_exclusive":True, "league_independent":True, "full_denominator":258,
          "selection":"at_least20_earlier_predictions_hits_not_lower_NLL_Brier_not_worse",
          "tie_break":"maximum_hits_then_minimum_NLL_then_fixed_spec_order",
          "previously_inspected_cohort":True, "untouched_holdout":False, "production_activation":False}


def execute(source, output, verify):
    path = source/"predictions.json"
    hashes = {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in
              (path, Path(__file__), ROOT/"scripts/research/research_incumbent_residual.py")}
    data = json.loads(path.read_text())
    assert len(data) == len({r["id"] for r in data}) == 258
    if verify:
        assert hashes == json.loads((output/"source_hashes.json").read_text())
        assert POLICY == json.loads((output/"policy.json").read_text())
        saved = json.loads((output/"predictions.json").read_text())
        saved_folds = json.loads((output/"folds.json").read_text())
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json", POLICY)
        save(output/"source_hashes.json", hashes)
    rows, folds = [], []
    checks = {"scalar_probabilities":0, "prior_date_checks":0}
    for day in sorted({r["date"] for r in data}):
        for league in sorted({r["league"] for r in data if r["date"] == day}):
            past = [r for r in rows if r["league"] == league and r["date"] < day]
            targets = [r for r in data if r["league"] == league and r["date"] == day]
            choices = []
            if len(past) >= 20:
                b = stats(past, "round94_best")
                for i, name in enumerate(SPECS):
                    c = stats(past, name)
                    if c["hits"] >= b["hits"] and c["nll"] <= b["nll"] and c["brier"] <= b["brier"]:
                        choices.append((-c["hits"], c["nll"], i, name))
            chosen = min(choices)[-1] if choices else "round94_best"
            for r in past:
                assert r["date"] < day and r["league"] == league
                checks["prior_date_checks"] += 1
            fold = {"date":day, "league":league, "selection_ids":[r["id"] for r in past],
                    "target_ids":[r["id"] for r in targets], "chosen":chosen}
            if verify:
                assert fold == saved_folds[len(folds)]
            folds.append(fold)
            for r in targets:
                b, market = r["arms"]["round94_best"], r["arms"]["market"]
                arms = {"round94_best":b}
                for name, alpha in SPECS.items():
                    z = (1-alpha)*np.log(b)+alpha*np.log(market)
                    p = np.exp(z-z.max())
                    arms[name] = (p/p.sum()).tolist()
                    if verify:
                        q = [b[k]**(1-alpha)*market[k]**alpha for k in range(3)]
                        np.testing.assert_allclose(arms[name], [v/math.fsum(q) for v in q],
                                                   atol=1e-12, rtol=0)
                        checks["scalar_probabilities"] += 1
                arms["prior_selected"] = arms[chosen]
                rows.append({**{k:r[k] for k in ("id", "date", "league", "label", "home", "away")},
                             "arms":arms})
        print(day, len(rows), "verified" if verify else "pooled", flush=True)
    names = list(rows[0]["arms"])
    summary = {"overall":{n:stats(rows, n) for n in names},
               "by_league":{l:{n:stats([r for r in rows if r["league"] == l], n) for n in names}
                            for l in sorted({r["league"] for r in rows})},
               "changes":{n:changes(rows, n) for n in names}}
    assert summary["overall"]["round94_best"]["hits"] == 153
    if verify:
        assert rows == saved and summary == json.loads((output/"summary.json").read_text())
        save(output/"verification.json", {"status":"PASS", **checks, "folds":len(folds)})
    else:
        save(output/"predictions.json", rows)
        save(output/"folds.json", folds)
        save(output/"summary.json", summary)
    print(json.dumps(summary["overall"], ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    execute(args.source.resolve(), args.output.resolve(), args.verify)
