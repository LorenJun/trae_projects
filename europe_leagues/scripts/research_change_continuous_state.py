"""同源数字球队ID的跨季连续状态研究，不推断或写回球队ID。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, summarize
from scripts.research_change_adjusted_state import build_features as adjusted_features
from scripts.research_change_process import build_features as process_features
from scripts.research_change_transfer_objective import fit_predict

POLICY = {
    "schema": "continuous_native_team_state_v1", "league_independent": True,
    "same_beijing_day_exclusive": True, "old_training_dependencies_gap_days": 2,
    "new_training_dependencies_gap_days": 1, "native_numeric_ids_only": True,
    "old_training_rows": "unchanged_complete_history_features",
    "new_features": "previous_season_and_current_season_past_native_id_history",
    "season_boundaries": "existing_ids_only_no_name_guess",
    "production_activation": False, "untouched_holdout": False,
    "previously_inspected_cohort": True, "scope": "posthoc_research",
}
SPECS = {f"carry_w{w}_c{c}": {"kind": "rbf", "weight": w, "C": c, "select": None}
         for w in (.1, .25, 1.) for c in (.3, 1., 3.)}


def build_features(raw, existing):
    # Only new-season feature dependencies become continuous. Old-season
    # features retain their stricter two-day historical gap.
    continuous = [{**r, "season": "2026"} for r in raw]
    new = [r for r in existing if r["season"] == "2026"]
    changes = process_features(continuous, adjusted_features(continuous, new))
    return [r for r in existing if r["season"] == "2025"]+changes


def run(round10, round9, output):
    round10, round9, output = [Path(p).resolve() for p in (round10, round9, output)]
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    paths = [round10/"raw.json", round10/"features.json", round9/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_adjusted_state.py",
             ROOT/"scripts/research_change_process.py", ROOT/"scripts/research_opponent_direction.py",
             ROOT/"scripts/research_change_transfer_objective.py",
             ROOT/"scripts/research_change_compact.py"]
    raw, existing, previous = [json.loads(p.read_text()) for p in paths[:3]]
    assert all(r["home_id"].isdigit() and r["away_id"].isdigit() for r in raw)
    features = build_features(raw, existing)
    index = {r["id"]: r for r in features}
    assert len(features) == 1867 and len(previous) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in previous}):
        for league in sorted({r["league"] for r in previous if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in previous if r["league"] == league and r["date"] == day]
            probs = {n: fit_predict(past, [index[r["id"]] for r in targets], spec)[0]
                     for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "maximum_training_date": max(r["date"] for r in past)})
            for j, r in enumerate(targets):
                arms = {"market": r["arms"]["market"],
                        "round9_best": r["arms"]["rbf_w2.0_c3.0_blend25_draw"]}
                pd = arms["round9_best"][1]
                for n, ps in probs.items():
                    arms[n] = ps[j]
                    for w in (.25, .5, .75):
                        p = (1-w)*np.array(arms["market"])+w*np.array(ps[j])
                        name = n+"_blend"+str(int(w*100))
                        arms[name] = p.tolist()
                        conditional = p[[0, 2]]/p[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-pd)*conditional[0], pd, (1-pd)*conditional[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "continuous native state complete", flush=True)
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
    for n in ("round10", "round9", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.round10, a.round9, a.output)
