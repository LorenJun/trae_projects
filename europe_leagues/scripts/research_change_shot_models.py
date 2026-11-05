"""用射门质量及其近期变化进行五联赛完整逐日研究。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, summarize
from scripts.research_change_shots import build_features
from scripts.research_change_opponent_style import fit_predict

SPECS = {
    "shots_linear003": ("linear", .003, .25),
    "shots_linear03": ("linear", .03, .25),
    "shots_rbf03": ("rbf", .3, .25),
    "shots_rbf1": ("rbf", 1., .25),
    "shots_boost": ("boost", 15., .25),
}
POLICY = {
    "same_beijing_day_exclusive": True, "league_independent": True,
    "old_gap_days": 2, "new_gap_days": 1, "untouched_holdout": False,
    "previously_inspected_cohort": True, "production_activation": False,
    "scope": "postmatch_refetched_history_posthoc_research",
    "missing_event_xg": "null_source_quality_with_mask_prior_window_mean_only",
    "no_known_history_fallback": "fixed_neutral_defaults_explicit_mask",
}


def run(capture, previous, output):
    capture, previous, output = map(lambda p: Path(p).resolve(), (capture, previous, output))
    assert not output.exists() and output.parent.is_dir()
    paths = [capture/"enriched_raw.json", capture/"capture_audit.json",
             previous/"features.json", previous/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_shots.py",
             ROOT/"scripts/research_change_opponent_style.py",
             ROOT/"scripts/research_change_compact.py"]
    raw, audit, old, before = [json.loads(p.read_text()) for p in paths[:4]]
    assert len(raw) == audit["complete"] == 2156 and not audit["failed"]
    features = build_features(raw, old)
    index = {r["id"]: r for r in features}
    assert len(features) == 1867 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            probs = {}
            for mode in ("only", "style"):
                def adapt(r):
                    return {**r, "style_features": r["shot_features"]+(
                        r["style_features"] if mode == "style" else [])}
                adapted = [adapt(r) for r in past]
                target_features = [adapt(index[r["id"]]) for r in targets]
                for name, spec in SPECS.items():
                    probs[name+"_"+mode] = fit_predict(adapted, target_features, spec)
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                best = r["arms"]["style_linear03_blend50_draw"]
                arms = {"market": r["arms"]["market"], "round13_best": best}
                for name, ps in probs.items():
                    arms[name] = ps[j]
                    for weight in (.25, .5):
                        p = (1-weight)*np.array(arms["market"])+weight*np.array(ps[j])
                        key = name+"_blend"+str(int(weight*100))
                        arms[key] = p.tolist()
                        cond = p[[0, 2]]/p[[0, 2]].sum()
                        pd = best[1]
                        arms[key+"_draw"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "shot-quality folds complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "feature_rows": len(features), "market_rows": len(rows)}
    for n, data in (("features", features), ("predictions", rows), ("folds", folds),
                    ("summary", summary), ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(), key=lambda x: x[1]["hits"],
                            reverse=True)[:8], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("capture", "previous", "output"):
        p.add_argument("--"+name, required=True)
    a = p.parse_args()
    run(a.capture, a.previous, a.output)
