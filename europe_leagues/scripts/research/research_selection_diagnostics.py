"""Fixed de-vig controls on real prematch quotes; no fitting or model activation."""
import argparse
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from domain.market_devig import proportional, power
from domain.market_quality import assess_full_real_market
from domain.prediction_evidence import BEIJING, parse_time


def analyze(rows):
    """Each target once in its league/day fold. Methods have no training state."""
    evaluated, excluded, seen = [], [], set()
    for row in rows:
        mid = row["id"]
        if mid in seen:
            raise ValueError("duplicate_diagnostic_target:"+mid)
        seen.add(mid)
        snapshot = row.get("market_snapshot") or {}
        kickoff, captured = parse_time(row.get("kickoff")), parse_time(snapshot.get("captured_at"))
        reason = ("invalid_time" if not kickoff or not captured else
                  "postkickoff_capture" if captured >= kickoff else
                  "three_market_gate" if not assess_full_real_market(snapshot)["passed"] else None)
        if reason:
            excluded.append({"id": mid, "league": row["league"], "date": row["date"], "reason": reason})
            continue
        day = kickoff.astimezone(BEIJING).date().isoformat()
        if day != row["date"] or row.get("maximum_dependency_date", "") >= day:
            raise ValueError("diagnostic_day_or_history_conflict:"+mid)
        quote = [float(snapshot["欧赔"]["final"][k]) for k in ("home", "draw", "away")]
        a, b = proportional(quote), power(quote)
        label = row["label"]
        if label not in (0, 1, 2):
            raise ValueError("invalid_diagnostic_label")
        selections = {}
        for name, p in (("proportional", a), ("power", b)):
            ranked = sorted(range(3), key=lambda i: p[i], reverse=True)
            # A controlled tail-only portfolio, NOT the full production selection policy.
            selections[name] = {}
            for cap in (.25, .20):
                chosen = [ranked[0]]
                while 1-sum(p[i] for i in chosen) > cap+1e-12:
                    chosen.append(ranked[len(chosen)])
                selections[name][str(cap)] = {"indices": chosen, "count": len(chosen),
                                             "covered": label in chosen}
        evaluated.append({"id": mid, "league": row["league"], "date": day, "label": label,
                          "captured_at": snapshot["captured_at"], "kickoff": row["kickoff"],
                          "quote": quote, "company": snapshot["欧赔"].get("company"),
                          "arms": {"proportional": a, "power": b}, "selections": selections,
                          "draw_threshold_cross": (a[1] >= .25) != (b[1] >= .25),
                          "model_prior_power_error": max(abs(p-q) for p, q in zip(b, row["market_prior"])),
                          "lineup_present": bool(snapshot.get("lineup")),
                          "cross_schedule_present": bool(snapshot.get("cross_competition_schedule"))})
    groups = {"all": evaluated}
    groups.update({league: [r for r in evaluated if r["league"] == league]
                   for league in sorted({r["league"] for r in evaluated})})
    folds = [{"league": league, "date": day,
              "target_ids": [r["id"] for r in evaluated if (r["league"], r["date"]) == (league, day)],
              "training_ids": [], "fitted": False}
             for league, day in sorted({(r["league"], r["date"]) for r in evaluated})]
    return {"schema": "selection_diagnostics_v1", "input_rows": len(rows),
            "rows": len(evaluated), "excluded": excluded, "evaluated": evaluated,
            "folds": folds, "summary": {g: metrics(rs) for g, rs in groups.items()},
            "rating_increment": {"status": "not_evaluable", "reason": "no_frozen_independent_grades"},
            "historical_research": True, "live_acceptance": False, "production_activation": False,
            "model_accuracy_improvement_claimed": False}


def metrics(rows):
    table = {"rows": len(rows), "draw_threshold_crossings": sum(r["draw_threshold_cross"] for r in rows)}
    if not rows:
        return table
    for arm in ("proportional", "power"):
        table[arm] = {
            "hits": sum(max(range(3), key=lambda i: r["arms"][arm][i]) == r["label"] for r in rows),
            "nll": -math.fsum(math.log(r["arms"][arm][r["label"]]) for r in rows)/len(rows),
            "brier": math.fsum(sum((p-int(i == r["label"]))**2
                                  for i, p in enumerate(r["arms"][arm])) for r in rows)/len(rows),
            "tail_controls": {cap: {
                "selection_count": sum(r["selections"][arm][cap]["count"] for r in rows),
                "covered": sum(r["selections"][arm][cap]["covered"] for r in rows),
                "draw_covered": sum(1 in r["selections"][arm][cap]["indices"]
                                    for r in rows if r["label"] == 1)}
                for cap in ("0.25", "0.2")}}
    table["model_prior_power_max_error"] = max(r["model_prior_power_error"] for r in rows)
    return table


def main(source, out):
    if not source.is_file() or not out.parent.is_dir() or out.exists():
        raise ValueError("diagnostic_input_or_output_invalid")
    rows = json.loads(source.read_text())
    result = analyze(rows)
    # Independent array metric check, plus target/outcome poison invariant for probabilities.
    import numpy as np
    y = np.array([r["label"] for r in result["evaluated"]])
    for name in ("proportional", "power"):
        p = np.array([r["arms"][name] for r in result["evaluated"]])
        m = result["summary"]["all"][name]
        if abs(float(-np.log(p[np.arange(len(y)), y]).mean())-m["nll"]) > 1e-12:
            raise ValueError("independent_nll_conflict")
        if abs(float(((p-np.eye(3)[y])**2).sum(1).mean())-m["brier"]) > 1e-12:
            raise ValueError("independent_brier_conflict")
    poisoned = deepcopy(rows)
    for r in poisoned:
        r["label"] = (r["label"]+1) % 3
    repeated = analyze(poisoned)
    if [r["arms"] for r in repeated["evaluated"]] != [r["arms"] for r in result["evaluated"]]:
        raise ValueError("diagnostic_target_label_leakage")
    result["verification"] = {"status": "PASS", "independent_numpy_metrics": True,
                              "target_label_poison": True,
                              "input_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                              "logic_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps({k: result[k] for k in ("rows", "excluded", "summary", "verification")},
                     ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    main(args.source.resolve(), args.output.resolve())
