"""独立枚举全部变点先验依赖，并复读完整258场三盘原文。"""
import argparse
from datetime import date
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_market_residual import snapshot_index
from domain.direction_market_cohort import reparse_asian
from domain.market_quality import assess_full_real_market


def execute(workspace, output):
    assert not output.exists() and output.parent.is_dir()
    source = workspace/"change_direction_round101_2026-10-31"
    rawpath = workspace/"change_direction_recovered_history_2026-10-31/raw.json"
    raw, features = load(rawpath), load(source/"features.json")
    baseline = workspace/"change_direction_round94_2026-10-31/predictions.json"
    originals = load(baseline)
    before = {r["id"]: r for r in originals}
    pricedpath = workspace/"change_direction_round39_2026-10-31/features.json"
    priced = {r["id"]: r for r in load(pricedpath)}
    frozen = load(source/"source_hashes.json")
    archives = [Path(p) for p in frozen if p.endswith(".gz")]
    assert len(archives) == 1
    indexed = snapshot_index(archives[0])
    assert len(raw) == 3908 and len(features) == 3686 and len(before) == len(originals) == 258
    history = {}
    for r in raw:
        for team in (r["home_id"], r["away_id"]):
            history.setdefault((r["league"], team), []).append(r)
    dependencies, target_gate = 0, []
    for r in features:
        assert len(r["cp_features"]) == 38 and np.isfinite(r["cp_features"]).all()
        day, gap = date.fromisoformat(r["date"]), 1 if r["season"] == "2026" else 2
        for s, team in enumerate((r["home_id"], r["away_id"])):
            candidates = []
            for q in history[r["league"], team]:
                age = (day-date.fromisoformat(q["date"])).days
                if gap <= age <= 365:
                    candidates.append(q)
            selected = sorted(candidates, key=lambda q: (q["date"], q["id"]))[-24:]
            assert [q["id"] for q in selected] == r["cp_dependency_ids"][s]
            assert selected and r["id"] not in r["cp_dependency_ids"][s]
            for q in selected:
                assert team in (q["home_id"], q["away_id"]) and q["league"] == r["league"]
                assert q["date"] < r["date"]
                dependencies += 1
        if r["id"] in before:
            target = before[r["id"]]
            assert all(r[k] == target[k] for k in ("id", "date", "league", "label", "goals"))
            e = priced[r["id"]]["market_evidence"]
            if "path" in e:
                p = Path(e["path"])
                assert hashlib.sha256(p.read_bytes()).hexdigest() == e["sha256"]
                snapshot = load(p)
            else:
                snapshot = indexed[e["canonical_snapshot_sha256"]]
            gate = assess_full_real_market(reparse_asian(snapshot)[0])
            assert gate["passed"], (r["id"], gate)
            final = snapshot["欧赔"]["final"]
            inv = np.array([1/float(final[k]) for k in ("home", "draw", "away")])
            np.testing.assert_allclose(inv/inv.sum(), target["arms"]["market"], atol=1e-10, rtol=0)
            assert snapshot.get("match_id") and snapshot.get("captured_at")
            target_gate.append({"id": r["id"], "match_id": snapshot["match_id"],
                                "captured_at": snapshot["captured_at"], "gate": gate})
    assert len(target_gate) == 258 and {r["id"] for r in target_gate} == set(before)
    initial = workspace/"change_direction_round101_initial_2026-10-31"
    equality = {}
    for name in ("features", "predictions", "folds", "summary", "policy"):
        a, b = initial/(name+".json"), source/(name+".json")
        assert load(a) == load(b), name
        equality[name] = {"initial_sha256": hashlib.sha256(a.read_bytes()).hexdigest(),
                          "current_sha256": hashlib.sha256(b.read_bytes()).hexdigest()}
    paths = [rawpath, source/"features.json", baseline, pricedpath, Path(__file__),
             ROOT/"domain/market_quality.py", ROOT/"domain/direction_market_cohort.py"]
    frozen.update({str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    for p, digest in frozen.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
    save(output, {"status": "PASS", "independent_feature_rows": len(features),
        "independent_team_history_windows": 2*len(features), "dependency_leaves": dependencies,
        "full_raw_three_market_targets": len(target_gate), "target_gates": target_gate,
        "serialization_correction": "tuple_to_JSON_array_before_policy_equality_only",
        "initial_corrected_full_outputs_equal": equality,
        "source_hashes": frozen, "production_activation": False, "untouched_holdout": False})
    print("PASS", len(features), "features", dependencies, "dependencies", len(target_gate), "three markets")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace", type=Path, default=ROOT.parent)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    execute(a.workspace.resolve(), a.output.resolve())
