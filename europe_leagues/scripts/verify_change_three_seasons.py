"""三季研究原文独立复算、依赖核对、未来污染及完整折重拟合。"""
import argparse
import copy
from datetime import date
import hashlib
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import (
    load, save, LEAGUES, native_time, BEIJING, build, SPECS, fit_predict, design)
from scripts.research_change_direction import summarize


def verify(capture, source, existing, output, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    for path, digest in load(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    raw = load(output/"raw.json")
    features, predictions = load(output/"features.json"), load(output/"predictions.json")
    fi, ri = {r["id"]: r for r in features}, {r["id"]: r for r in raw}
    assert len(fi) == len(features) and len(ri) == len(raw)
    assert len(predictions) == len({r["id"] for r in predictions}) == 258
    captured = {r["id"]: r for r in load(capture/"raw.json")}
    source_checks = 0
    for audit in load(capture/"capture_audit.json"):
        assert hashlib.sha256(Path(audit["path"]).read_bytes()).hexdigest() == audit["sha256"]
        assert audit["captured_at_utc"] <= audit["completed_at_utc"]
    for code, league in LEAGUES.items():
        payload = load(capture/(code+"_2024.raw"))
        for m in payload["dates"]:
            if not m["isResult"]:
                continue
            r = captured["native2024:"+league+":"+str(m["id"])]
            assert r["date"] == native_time(m["datetime"]).astimezone(BEIJING).date().isoformat()
            goals, xg, stats = [], [], []
            for side in ("h", "a"):
                team = payload["teams"][str(m[side]["id"])]
                hs = [h for h in team["history"] if h["date"] == m["datetime"] and h["h_a"] == side]
                assert len(hs) == 1
                h = hs[0]
                other = "a" if side == "h" else "h"
                assert h["scored"] == int(m["goals"][side]) and h["missed"] == int(m["goals"][other])
                assert abs(h["xG"]-float(m["xG"][side])) < 1e-5
                assert abs(h["xGA"]-float(m["xG"][other])) < 1e-5
                goals.append(h["scored"])
                xg.append(h["xG"])
                stats.append([h["npxG"], h["npxGA"],
                    math.log1p(h["ppda"]["att"]/max(1, h["ppda"]["def"])),
                    math.log1p(h["ppda_allowed"]["att"]/max(1, h["ppda_allowed"]["def"])),
                    h["deep"], h["deep_allowed"], h["xpts"],
                    (h["xG"]-h["npxG"])/max(.1, h["xG"])])
            assert r["goals"] == goals
            np.testing.assert_allclose(r["xg"], xg, atol=1e-5, rtol=0)
            np.testing.assert_allclose(r["process_statistics"], stats, atol=1e-12, rtol=0)
            assert r["label"] == (0 if goals[0] > goals[1] else 1 if goals[0] == goals[1] else 2)
            source_checks += 1
    assert source_checks == len(captured)
    dependencies = 0
    for r in features:
        gap = 1 if r["season"] == "2026" else 2
        ids = r["adjusted_dependency_ids"]+r["style_dependency_ids"]
        ids += [id_ for group in r["process_dependency_ids"] for id_ in group]
        for id_ in ids:
            q = ri[id_]
            assert q["league"] == r["league"]
            assert (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap
            dependencies += 1
        assert np.isfinite(design(r)).all()
    print(source_checks, "source matches and", dependencies, "past dependencies verified", flush=True)
    # One simultaneous five-league future/raw pollution rebuild.
    probe_targets = [min((r for r in predictions if r["league"] == league),
                         key=lambda r: (r["date"], r["id"])) for league in LEAGUES.values()]
    cutoffs = {r["league"]: r["date"] for r in probe_targets}
    corrupted = copy.deepcopy(raw)
    for r in corrupted:
        if r["date"] >= cutoffs[r["league"]]:
            r.update(goals=[30, 40], xg=[20., 30.], label=2,
                     process_statistics=[[9.]*8, [11.]*8])
    polluted = {r["id"]: r for r in build(corrupted, load(existing/"features.json"))}
    for r in probe_targets:
        np.testing.assert_allclose(design(fi[r["id"]]), design(polluted[r["id"]]), atol=1e-11, rtol=0)
    by_prediction = {r["id"]: r for r in predictions}
    refits, probes, blends = 0, 0, 0
    for fold in load(output/"folds.json"):
        expected = [r["id"] for r in features if r["league"] == fold["league"] and r["date"] < fold["date"]]
        assert expected == fold["training_ids"]
        past, targets = [fi[id_] for id_ in expected], [fi[id_] for id_ in fold["target_ids"]]
        assert all(r["league"] == fold["league"] and r["date"] == fold["date"] for r in targets)
        for name, spec in SPECS.items():
            p = fit_predict(past, targets, spec)
            refits += 1
            for r, probability in zip(targets, p):
                saved = by_prediction[r["id"]]
                np.testing.assert_allclose(saved["arms"][name], probability, atol=1e-10, rtol=0)
                best = np.array(saved["arms"]["round22_best"])
                for source_name in ("market", "round22_best"):
                    for w in (.25, .5):
                        q = w*np.array(probability)+(1-w)*np.array(saved["arms"][source_name])
                        arm = name+"_"+source_name+"_blend"+str(int(w*100))
                        np.testing.assert_allclose(saved["arms"][arm], q, atol=1e-12, rtol=0)
                        direction = q[[0, 2]]/q[[0, 2]].sum()
                        np.testing.assert_allclose(saved["arms"][arm+"_incumbent_draw"],
                            [(1-best[1])*direction[0], best[1], (1-best[1])*direction[1]],
                            atol=1e-12, rtol=0)
                        blends += 2
            if any(r["id"] in {t["id"] for t in probe_targets} for r in targets):
                changed = copy.deepcopy(targets)
                for r in changed:
                    r.update(label=2, goals=[80, 90], xg=[20., 30.],
                             process_statistics=[[50.]*8]*2, arms={"market": [.99, .005, .005]})
                np.testing.assert_allclose(fit_predict(past, changed, spec), p, atol=1e-10, rtol=0)
                probes += 1
        print(fold["date"], fold["league"], refits, "refits complete", flush=True)
    for r in predictions:
        for p in r["arms"].values():
            assert len(p) == 3 and all(math.isfinite(x) and 0 < x < 1 for x in p)
            assert abs(sum(p)-1) < 1e-10
    recomputed = summarize(predictions, list(predictions[0]["arms"]))
    summary = load(output/"summary.json")
    for key in recomputed:
        assert summary[key] == recomputed[key]
    save(receipt, {"status": "PASS", "source_matches_independently_recomputed": source_checks,
        "past_dependency_checks": dependencies, "future_raw_rebuild_targets": len(probe_targets),
        "complete_model_refits": refits, "target_inference_probes": probes,
        "independent_blend_checks": blends, "full_market_denominator": 258,
        "untouched_holdout": False, "production_activation": False})
    print("PASS", receipt, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("capture", "source", "existing", "output", "receipt"):
        p.add_argument("--"+name, required=True)
    a = p.parse_args()
    verify(*[Path(x).resolve() for x in (a.capture, a.source, a.existing, a.output, a.receipt)])
