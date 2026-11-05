"""以更早真实赛季训练原生OOF，再学习与三盘概率的历史互补。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save, fit_predict, SPECS as BASE_SPECS, POLICY
from scripts.research_change_native_oof import meta_predict, SPECS as META_SPECS
from scripts.research_change_direction import summarize

BASES = {n: BASE_SPECS[n] for n in ("native_linear003", "native_rbf1", "native_boost")}


def build(source, output):
    assert output.parent.is_dir() and not output.exists()
    features = load(source/"features.json")
    assert {r["season"] for r in features} == {"2024", "2025", "2026"}
    targets_all = [r for r in features if r["season"] != "2024"]
    assert len(targets_all) == 1867
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in targets_all}):
        for league in sorted({r["league"] for r in targets_all if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in targets_all if r["league"] == league and r["date"] == day]
            ready = len(past) >= 60 and len({r["label"] for r in past}) == 3
            outputs = {n: fit_predict(past, targets, spec) for n, spec in BASES.items()} if ready else {}
            folds.append({"league": league, "date": day, "learned": ready,
                          "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            rows.extend({**r, "oof_eligible": ready, "native_tactical_features": [],
                         "probs": {n: p[j] for n, p in outputs.items()}}
                        for j, r in enumerate(targets))
        print(day, len(rows), "three-season historical OOF complete", flush=True)
    for n, value in (("oof", rows), ("base_folds", folds), ("base_specs", BASES),
                     ("policy", {**POLICY, "minimum_base_rows": 60,
                                 "base_has_market_input": False,
                                 "minimum_meta_rows": 30})):
        save(output/(n+".json"), value)
    paths = [source/"features.json", Path(__file__), ROOT/"scripts/research_change_three_seasons.py",
             ROOT/"scripts/research_change_native_oof.py"]
    save(output/"source_hashes.json", {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})


def evaluate(output, market, incumbent):
    native = {r["id"]: r for r in load(output/"oof.json")}
    before = {r["id"]: r for r in load(incumbent/"predictions.json")}
    market_rows = load(market/"oof.json")
    joined = []
    for r in market_rows:
        n = native[r["id"]]
        assert all(n[k] == r[k] for k in ("id", "league", "date", "season", "label"))
        if r["oof_eligible"] and n["oof_eligible"]:
            # The shared meta API sees only true 2025/2026 seasons, so its
            # legacy old-weight check is exact. 2024 is base training only.
            assert n["season"] in ("2025", "2026")
            joined.append({**n, "probs": {**r["probs"], **n["probs"]}})
    targets_all = [r for r in joined if r["id"] in before]
    assert len(targets_all) == 258
    rows, folds = [], []
    for day in sorted({r["date"] for r in targets_all}):
        for league in sorted({r["league"] for r in targets_all if r["date"] == day}):
            past = [r for r in joined if r["league"] == league and r["date"] < day]
            targets = [r for r in targets_all if r["league"] == league and r["date"] == day]
            assert len(past) >= 30 and len({r["label"] for r in past}) == 3
            outputs = {n: meta_predict(past, targets, spec) for n, spec in META_SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                          "target_ids": [r["id"] for r in targets]})
            for j, r in enumerate(targets):
                best = np.array(before[r["id"]]["arms"]["gate_ridge3.0"])
                arms = {"market": r["probs"]["market"], "round22_best": best.tolist()}
                arms.update({n: r["probs"][n] for n in BASES})
                for n, p in outputs.items():
                    arms[n] = p[j]
                    arms[n+"_incumbent50"] = (.5*np.array(p[j])+.5*best).tolist()
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "expanded historical complement complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": load(output/"policy.json"),
               "native_oof_rows": len(native), "meta_oof_rows": len(joined),
               "base_cold_start": sum(not r["oof_eligible"] for r in native.values())}
    for n, value in (("joined_oof", joined), ("predictions", rows), ("folds", folds),
                     ("summary", summary), ("meta_specs", META_SPECS)):
        save(output/(n+".json"), value)
    hashes = load(output/"source_hashes.json")
    for path in (market/"oof.json", incumbent/"predictions.json"):
        hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    save(output/"source_hashes.json", hashes)
    print(sorted((n, v["hits"]) for n, v in summary["overall"].items()), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--phase", choices=("build", "evaluate"), required=True)
    p.add_argument("--source")
    p.add_argument("--market")
    p.add_argument("--incumbent")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    if a.phase == "build":
        build(Path(a.source).resolve(), Path(a.output).resolve())
    else:
        evaluate(Path(a.output).resolve(), Path(a.market).resolve(), Path(a.incumbent).resolve())
