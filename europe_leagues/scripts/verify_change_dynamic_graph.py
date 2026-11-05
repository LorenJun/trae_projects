"""复核动态攻防图的完整分母、时间衰减、训练折与目标污染不变性。"""
import argparse
from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_dynamic_graph import SPECS, fit_predict
from scripts.verify_change_direction import check_metrics


def run(raw_path, source, current, output):
    raw_path, source, current, output = map(
        lambda p: Path(p).resolve(), (raw_path, source, current, output))
    raw = json.loads(raw_path.read_text())
    ri = {r["id"]: r for r in raw}
    before = json.loads((source/"predictions.json").read_text())
    rows = json.loads((current/"predictions.json").read_text())
    oi = {r["id"]: r for r in before}
    assert len(rows) == len({r["id"] for r in rows}) == len(oi) == 258
    assert {r["id"] for r in rows} == set(oi)
    for r in rows:
        assert all(r[k] == oi[r["id"]][k] for k in ("date", "league", "goals", "label"))
    summary = json.loads((current/"summary.json").read_text())
    for arm, metric in summary["overall"].items():
        check_metrics(rows, arm, metric)
        for league, arms in summary["by_league"].items():
            check_metrics([r for r in rows if r["league"] == league], arm, arms[arm])
        for month, arms in summary["by_month"].items():
            check_metrics([r for r in rows if r["date"][:7] == month], arm, arms[arm])
    folds = json.loads((current/"folds.json").read_text())
    assert len(folds) == 88
    for f in folds:
        day = f["date"]
        past = [r for r in raw if r["league"] == f["league"] and r["date"] < day]
        assert set(f["training_ids"]) == {r["id"] for r in past}
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == day]
        for n, spec in SPECS.items():
            p, state = fit_predict(past, [ri[r["id"]] for r in targets], day, spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], rtol=0, atol=1e-12)
            np.testing.assert_allclose(state["parameters"], f["fits"][n]["parameters"],
                                       rtol=0, atol=1e-12)
            assert state["maximum_training_date"] < day
            # Independently reconstruct each fitted intensity from team effects.
            team = {value: j for j, value in enumerate(state["teams"])}
            count = len(team)
            b = state["parameters"]
            expected = []
            for r in targets:
                h, a = ri[r["id"]]["home_id"], ri[r["id"]]["away_id"]
                expected.append([
                    np.clip(np.exp(b[team[h]]+b[count+team[a]]+b[-2]+b[-1]), .15, 5.),
                    np.clip(np.exp(b[team[a]]+b[count+team[h]]+b[-2]), .15, 5.)])
            np.testing.assert_allclose(expected, state["expected_goals"], rtol=0, atol=1e-12)
        print(day, f["league"], "dynamic graph refits PASS", flush=True)
    probes = []
    for league in sorted({r["league"] for r in rows}):
        day = max(r["date"] for r in rows if r["league"] == league)
        poisoned = deepcopy(raw)
        for r in poisoned:
            if r["date"] >= day:
                r["goals"], r["xg"], r["label"] = [99, 88], [999., 888.], 2
        pi = {r["id"]: r for r in poisoned}
        past = [r for r in poisoned if r["league"] == league and r["date"] < day]
        targets = [r for r in rows if r["league"] == league and r["date"] == day]
        for n, spec in SPECS.items():
            p, _ = fit_predict(past, [pi[r["id"]] for r in targets], day, spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], rtol=0, atol=1e-12)
        probes.append({"league": league, "date": day, "target_future_pollution": "PASS"})
    source_compatibility = []
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        content = Path(p).read_bytes()
        actual = hashlib.sha256(content).hexdigest()
        if actual != digest and p.endswith("/research_change_shot_score.py"):
            # That module's output-directory precondition alone was amended
            # after this run to resume an empty interrupted research directory.
            restored = content.decode().replace(
                "assert output.parent.is_dir() and (not output.exists() or not any(output.iterdir()))",
                "assert not output.exists() and output.parent.is_dir()").replace(
                "output.mkdir(exist_ok=True)", "output.mkdir()").encode()
            assert hashlib.sha256(restored).hexdigest() == digest
            source_compatibility.append({"path": p, "original_sha256": digest,
                "current_sha256": actual, "verified_change": "run_output_directory_only",
                "inference_functions_changed": False})
        else:
            assert actual == digest
    result = {"status": "PASS", "raw_rows": len(raw), "samples": len(rows),
              "folds": len(folds), "refits": len(folds)*len(SPECS),
              "probes": probes, "arms": len(summary["overall"]),
              "source_compatibility": source_compatibility,
              "scope": "posthoc_research_not_online_acceptance"}
    assert output.parent.is_dir() and not output.exists()
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("raw", "source", "current", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.raw, a.source, a.current, a.output)
