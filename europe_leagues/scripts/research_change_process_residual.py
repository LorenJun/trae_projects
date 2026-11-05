"""学习动态过程与三盘之间的残差；全队列逐日隔离研究。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, summarize
from scripts.research_change_compact import compact, draw_design
from scripts.research_change_market_residual import offset_fit_predict

POLICY = {
    "schema": "process_market_residual_v1", "league_independent": True,
    "same_beijing_day_exclusive": True, "minimum_market_rows": 20,
    "ridges": [.3, 1., 3.], "maximum_logit_correction": .5,
    "production_activation": False, "previously_inspected_cohort": True,
    "untouched_holdout": False, "scope": "posthoc_research",
}


def run(round5, round2, round6, output):
    round5, round2, round6, output = map(lambda p: Path(p).resolve(), (round5, round2, round6, output))
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    paths = [round5/"features.json", round2/"predictions.json", round6/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_market_residual.py",
             ROOT/"scripts/research_change_compact.py"]
    features, market, previous = [json.loads(p.read_text()) for p in paths[:3]]
    index, pi = {r["id"]: r for r in features}, {r["id"]: r for r in previous}
    assert len(features) == 1390 and len(market) == len(previous) == 258
    rows = []
    for row in market:
        x = index[row["id"]]["change_features"]
        rows.append({**row, "residual_features": [
            *compact(x), *draw_design(x), *row["residual_features"][-15:]]})
    output.mkdir()
    predictions, folds = [], []
    for day in sorted({r["date"] for r in rows}):
        for league in sorted({r["league"] for r in rows if r["date"] == day}):
            past = [r for r in rows if r["league"] == league and r["date"] < day]
            targets = [r for r in rows if r["league"] == league and r["date"] == day]
            probs = {}
            for mode in ("multiclass", "draw"):
                for ridge in POLICY["ridges"]:
                    name = mode+"_"+str(ridge)
                    probs[name] = (offset_fit_predict(past, targets, ridge, mode)
                                   if len(past) >= 20 else [r["arms"]["market"] for r in targets])
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "training_scope": "prior_market_rows",
                          "maximum_training_date": max((r["date"] for r in past), default=None)})
            for j, row in enumerate(targets):
                arms = {"market": row["arms"]["market"],
                        "round6_best": pi[row["id"]]["arms"]["compact_svc1_blend50_draw_residual"]}
                for name, values in probs.items():
                    arms[name] = values[j]
                    if name.startswith("draw"):
                        direction = np.array(pi[row["id"]]["arms"]["compact_svc1_blend50"])
                        conditional = direction[[0, 2]]/direction[[0, 2]].sum()
                        pd = values[j][1]
                        arms[name+"_compact_direction"] = [
                            (1-pd)*conditional[0], pd, (1-pd)*conditional[1]]
                predictions.append({**{k: row[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")},
                    "residual_features": row["residual_features"], "arms": arms})
        print(day, len(predictions), "process market residual completed", flush=True)
    summary = {**summarize(predictions, list(predictions[0]["arms"])), "policy": POLICY,
               "feature_rows": len(features), "market_rows": len(predictions)}
    for name, data in (("predictions", predictions), ("folds", folds),
                       ("summary", summary), ("policy", POLICY)):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps(
        {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(summary["overall"], indent=2))
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--round5", required=True)
    p.add_argument("--round2", required=True)
    p.add_argument("--round6", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.round5, a.round2, a.round6, a.output)
