"""按统一窗口与真实球队ID追回冷启动训练场次，不改评估分母。"""
import argparse
from datetime import date, timedelta
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_uniform_history import build, SPECS
from scripts.research_change_three_seasons import load, save, fit_predict
from scripts.research_change_direction import summarize


def recover(source, output):
    assert output.parent.is_dir() and not output.exists()
    raw, existing = load(source/"raw.json"), load(source/"features.json")
    assert len(raw) == 3908 and len(existing) == 3474
    known = {r["id"] for r in existing}
    additions, exclusions = [], []
    for r in raw:
        if r["id"] in known:
            continue
        gap = 1 if r["season"] == "2026" else 2
        day = date.fromisoformat(r["date"])
        lower = (day-timedelta(days=365)).isoformat()
        past = [q for q in raw if q["league"] == r["league"] and lower <= q["date"]
                and (day-date.fromisoformat(q["date"])).days >= gap]
        support = [sum(t in (q["home_id"], q["away_id"]) for q in past)
                   for t in (r["home_id"], r["away_id"])]
        if min(support) >= 3:
            additions.append(r)
        else:
            exclusions.append({"id": r["id"], "league": r["league"], "season": r["season"],
                               "date": r["date"], "team_support": support,
                               "reason": "fewer_than_three_prior_native_id_observations"})
    output.mkdir()
    built = build(raw, additions)
    features = existing+built
    assert len(features) == 3686 and len({r["id"] for r in features}) == 3686
    for name, value in (("raw", raw), ("features", features), ("recovery", {
            "original_rows": len(existing), "added_rows": len(built),
            "added_ids": [r["id"] for r in built],
            "added_by_season": {s: sum(r["season"] == s for r in built)
                                for s in ("2024", "2025", "2026")},
            "exclusions": exclusions}), ("policy", {
                **load(source/"policy.json"), "training_cold_start_recovered_from_native_ids": True,
                "eval_targets": "unchanged_complete_258"})):
        save(output/(name+".json"), value)
    paths = [source/"raw.json", source/"features.json", source/"source_hashes.json", Path(__file__),
             ROOT/"scripts/research_change_uniform_history.py",
             ROOT/"scripts/research_change_adjusted_state.py",
             ROOT/"scripts/research_change_process.py",
             ROOT/"scripts/research_change_opponent_style.py"]
    save(output/"source_hashes.json", {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print(len(features), "recovered training features; added", len(built), flush=True)


def evaluate(source, incumbent, output):
    assert output.parent.is_dir() and not output.exists()
    features = load(source/"features.json")
    fi = {r["id"]: r for r in features}
    before = load(incumbent/"predictions.json")
    assert len(features) == 3686 and len(before) == 258
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            ps = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                  for n, spec in SPECS.items()}
            folds.append({"league": league, "date": day, "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                best = np.array(r["arms"]["gate_ridge3.0"])
                arms = {"market": r["arms"]["market"], "round22_best": best.tolist()}
                for n, p in ps.items():
                    arms[n] = p[j]
                    for w in (.25, .5):
                        q = w*np.array(p[j])+(1-w)*best
                        name = n+"_incumbent"+str(int(100*w))
                        arms[name] = q.tolist()
                        cond = q[[0, 2]]/q[[0, 2]].sum()
                        arms[name+"_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
        print(day, len(rows), "recovered history predictions complete", flush=True)
    assert len(rows) == 258
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": load(source/"policy.json"),
               "training_feature_rows": len(features), "recovery": load(source/"recovery.json")}
    for n, value in (("predictions", rows), ("folds", folds), ("summary", summary), ("specs", SPECS)):
        save(output/(n+".json"), value)
    paths = [source/"features.json", source/"source_hashes.json", incumbent/"predictions.json",
             Path(__file__), ROOT/"scripts/research_change_three_seasons.py"]
    save(output/"source_hashes.json", {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    print(sorted((n, m["hits"]) for n, m in summary["overall"].items()), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--phase", choices=("recover", "evaluate"), required=True)
    for n in ("source", "incumbent", "output"):
        p.add_argument("--"+n)
    a = p.parse_args()
    if a.phase == "recover":
        recover(Path(a.source).resolve(), Path(a.output).resolve())
    else:
        evaluate(Path(a.source).resolve(), Path(a.incumbent).resolve(), Path(a.output).resolve())
