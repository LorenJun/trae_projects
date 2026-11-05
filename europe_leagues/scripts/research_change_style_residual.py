"""联赛独立学习对手风格与真实盘口的平局/方向残差。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, summarize
from scripts.research_change_compact import draw_design
from scripts.research_change_market_residual import offset_fit_predict

POLICY = {
    "schema": "style_market_residual_v1", "league_independent": True,
    "same_beijing_day_exclusive": True, "minimum_market_rows": 20,
    "maximum_logit_correction": .5, "ridges": [.3, 1., 3.],
    "previously_inspected_cohort": True, "untouched_holdout": False,
    "production_activation": False, "scope": "posthoc_research",
}


def make_rows(features, previous, market):
    fi, mi = {r["id"]: r for r in features}, {r["id"]: r for r in market}
    rows = []
    for r in previous:
        f = fi[r["id"]]
        # Signed matchup differences become symmetric for draw learning.
        style = f["style_features"]
        rows.append({**r, "residual_features": [
            *draw_design(f["change_features"]),
            *np.abs(style[:27]).tolist(), *style[27:],
            *mi[r["id"]]["residual_features"][-15:]]})
    return rows


def run(round2, round13, output):
    round2, round13, output = [Path(p).resolve() for p in (round2, round13, output)]
    assert not output.exists() and output.parent.is_dir()
    paths = [round13/"features.json", round13/"predictions.json", round2/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_market_residual.py",
             ROOT/"scripts/research_change_compact.py", ROOT/"scripts/research_change_direction.py"]
    features, previous, market = [json.loads(p.read_text()) for p in paths[:3]]
    assert len(features) == 1867 and len(previous) == len(market) == 258
    rows = make_rows(features, previous, market)
    output.mkdir()
    predictions, folds = [], []
    for day in sorted({r["date"] for r in rows}):
        for league in sorted({r["league"] for r in rows if r["date"] == day}):
            past = [r for r in rows if r["league"] == league and r["date"] < day]
            targets = [r for r in rows if r["league"] == league and r["date"] == day]
            probs = {}
            for mode in ("draw", "multiclass"):
                for ridge in POLICY["ridges"]:
                    name = mode+"_"+str(ridge)
                    probs[name] = (offset_fit_predict(past, targets, ridge, mode)
                                   if len(past) >= POLICY["minimum_market_rows"]
                                   else [r["arms"]["market"] for r in targets])
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max((r["date"] for r in past), default=None)})
            for j, r in enumerate(targets):
                best = r["arms"]["style_linear03_blend50_draw"]
                arms = {"market": r["arms"]["market"], "round13_best": best}
                for n, ps in probs.items():
                    arms[n] = ps[j]
                    if n.startswith("draw"):
                        c = np.array(best)[[0, 2]]
                        c /= c.sum()
                        pd = ps[j][1]
                        arms[n+"_style_direction"] = [(1-pd)*c[0], pd, (1-pd)*c[1]]
                predictions.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")},
                    "residual_features": r["residual_features"], "arms": arms})
        print(day, len(predictions), "style residual folds complete", flush=True)
    summary = {**summarize(predictions, list(predictions[0]["arms"])), "policy": POLICY}
    for n, data in (("predictions", predictions), ("folds", folds), ("summary", summary),
                    ("policy", POLICY)):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("round2", "round13", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.round2, a.round13, a.output)
