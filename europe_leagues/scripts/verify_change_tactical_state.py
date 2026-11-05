"""历史战术变化独立标量重建、原文身份及完整逐日预测复核。"""
import argparse
from datetime import date, datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_joint_markets import fit_predict
from scripts.research_change_tactical_state import hierarchy_predict


def read(path):
    return json.loads(path.read_text())


def scalar_statistics(mine, other):
    a, b = [{s["name"]: s.get("displayValue") for s in row["statistics"]} for row in (mine, other)]
    def value(d, key):
        try:
            return float(str(d.get(key)).replace("%", "").replace(",", ""))
        except (TypeError, ValueError):
            return float("nan")
    def fraction(x, y):
        return x/y if np.isfinite(x) and np.isfinite(y) and y > 0 else float("nan")
    p, passes, shots = value(a, "possessionPct"), value(a, "totalPasses"), value(a, "totalShots")
    v = [p/100, fraction(value(a, "accuratePasses"), passes),
         fraction(value(a, "totalLongBalls"), passes), fraction(value(a, "totalCrosses"), passes),
         fraction(passes, p)/10, fraction(shots, p), fraction(value(a, "shotsOnTarget"), shots)]
    for names, scale in ((["wonCorners"], 10), (["totalTackles", "interceptions"], 30),
                         (["totalClearance"], 30), (["foulsCommitted"], 20), (["redCards"], 1)):
        v.append((sum(value(a, k) for k in names)-sum(value(b, k) for k in names))/scale)
    return v


def scalar_history(past):
    if not past:
        return [float("nan")]*30+[0.]+[float("nan")]*8
    def average(values):
        known = [v for v in values if np.isfinite(v)]
        return sum(known)/len(known) if known else float("nan")
    means, trends = [], []
    for k in range(12):
        means.append(average([r["statistics"][k] for r in past]))
        trends.append(average([r["statistics"][k] for r in past[-3:]])-
                      average([r["statistics"][k] for r in past[:-3]])
                      if len(past) >= 6 else float("nan"))
    continuity, formations = [], []
    for i in range(1, len(past)):
        a, b = past[i-1], past[i]
        if len(set(a["starters"])) == len(set(b["starters"])) == 11:
            continuity.append(sum(player in b["starters"] for player in set(a["starters"]))/11)
        if a["formation"] and b["formation"]:
            formations.append(float(a["formation"] != b["formation"]))
    known = sum(np.isfinite(v) for r in past for v in r["statistics"])
    base = means+trends+[average(continuity), average(continuity[-3:]),
                         average(formations), average(formations[-3:]),
                         known/(12*len(past)), len(continuity)/max(1, len(past)-1), len(past)/10]
    shapes = []
    for r in past:
        try:
            shape = [int(v) for v in r["formation"].split("-")]
            if sum(shape) != 10 or len(shape) < 3:
                raise ValueError("invalid_formation")
            shapes.append([shape[0]/5, shape[-1]/3, float(shape[0] == 3), float(shape[0] == 5)])
        except (ValueError, TypeError, AttributeError):
            shapes.append([float("nan")]*4)
    shape_means = [average([r[k] for r in shapes]) for k in range(4)]
    shape_trends = [average([r[k] for r in shapes[-3:]])-average([r[k] for r in shapes[:-3]])
                    if len(past) >= 6 else float("nan") for k in range(4)]
    return base+shape_means+shape_trends


def rebuild(row, observations):
    vectors, deps = [], []
    for side in ("home", "away"):
        history = [r for r in observations if r["league"] == row["league"] and
                   r["native_team_id"] == str(row[side+"_id"]) and
                   (date.fromisoformat(row["date"])-date.fromisoformat(r["date"])).days >=
                   (2 if row["season"] == "2025" else 1)]
        history.sort(key=lambda r: (r["date"], r["native_id"]))
        history = history[-10:]
        vectors.append(scalar_history(history))
        deps.append([r["native_id"] for r in history])
    return [a-b for a, b in zip(*vectors)]+[(a+b)/2 for a, b in zip(*vectors)], deps


def verify(source, capture, output, receipt, feature_source=None):
    assert receipt.parent.is_dir() and not receipt.exists()
    for path, digest in read(output/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    native = {r["id"]: r for r in read(source/"features.json")}
    feature_source = feature_source or output
    features = read(feature_source/"features.json")
    observations = read(feature_source/"observations.json")
    names = read(feature_source/"feature_names.json")
    assert len(names) == len(set(names)) == 94
    oi = {(r["native_id"], r["native_team_id"]): r for r in observations}
    receipts = read(capture/"receipts.json")
    assert len(native) == len(features) == len(receipts) == 1433 and len(oi) == len(observations) == 2866
    assert not read(capture/"failures.json")
    for rec in receipts:
        path = Path(rec["path"])
        assert hashlib.sha256(path.read_bytes()).hexdigest() == rec["sha256"]
        data = read(path)
        assert str(data["header"]["id"]) == rec["event_id"]
        c = data["header"]["competitions"][0]
        assert c["status"]["type"]["completed"] is True
        dt = datetime.fromisoformat(c["date"].replace("Z", "+00:00"))
        assert dt.astimezone(timezone(timedelta(hours=8))).date().isoformat() == rec["native_date"]
        row = native[rec["native_id"]]
        assert row["date"] == rec["native_date"] and row["league"] == rec["league"]
        box = data["boxscore"]["teams"]
        for side, mapping in zip(("home", "away"), rec["mapping"]):
            assert str(row[side+"_id"]) == mapping["native_id"]
            competitor = next(x for x in c["competitors"] if x["homeAway"] == side)
            assert str(competitor["team"]["id"]) == mapping["espn_id"]
            mine = next(x for x in box if str(x["team"]["id"]) == mapping["espn_id"])
            other = next(x for x in box if str(x["team"]["id"]) != mapping["espn_id"])
            expected = oi[(row["id"], str(row[side+"_id"]))]
            np.testing.assert_allclose(scalar_statistics(mine, other), expected["statistics"],
                                       atol=1e-12, equal_nan=True)
            roster = next((x for x in data.get("rosters", []) if
                           str(x["team"]["id"]) == mapping["espn_id"]), {})
            assert expected["starters"] == [str(p["athlete"]["id"]) for p in roster.get("roster", []) if p.get("starter") is True]
            assert expected["formation"] == roster.get("formation")
    dependency = {r["id"]: r for r in read(feature_source/"dependencies.json")}
    probes = []
    for row in features:
        v, deps = rebuild(row, observations)
        np.testing.assert_allclose(v, row["tactical_features"], atol=1e-12, equal_nan=True)
        assert deps == dependency[row["id"]]["history_ids"]
        m = native[row["id"]]["market_features"]
        d, a = v[:39], v[39:]
        g = m[0]-m[2]
        interaction = [d[0]*a[5], d[1]*a[8], d[2]*a[9], d[3]*a[9],
                       d[5]*a[6], d[6]*a[5], d[8]*a[0], d[9]*a[2],
                       d[24]*g, d[25]*g, a[26]*abs(g), a[27]*abs(g),
                       d[12]*g, d[17]*g, a[17]*m[8], a[18]*m[8]]
        np.testing.assert_allclose(interaction, row["tactical_matchup_features"],
                                   atol=1e-12, equal_nan=True)
        np.testing.assert_allclose(m+v+interaction, row["market_features"],
                                   atol=1e-12, equal_nan=True)
        for k, value in native[row["id"]].items():
            if k != "market_features":
                np.testing.assert_equal(value, row[k])
        if row["league"] not in probes:
            corrupted = [{**r, "statistics": [99.]*12, "starters": ["fake"], "formation": "9-0-1"}
                         if r["date"] >= row["date"] else r for r in observations]
            new_v, new_deps = rebuild(row, corrupted)
            np.testing.assert_allclose(new_v, v, atol=1e-12, equal_nan=True)
            assert deps == new_deps
            probes.append(row["league"])
    print("1433 tactical states and 2866 original team observations independently rebuilt", flush=True)
    rows, folds, summary, specs = [read(output/(n+".json")) for n in ("predictions", "folds", "summary", "specs")]
    predictor = hierarchy_predict if summary["policy"].get("design") == "hierarchy" else fit_predict
    if summary["policy"].get("design") == "kernel":
        from scripts.research_change_joint_kernel import fit_predict as kernel_predict
        def predictor(past, targets, spec):
            return kernel_predict(past, targets, spec)[0]
    if summary["policy"].get("design") == "compact":
        selected = [0, 1, 2, 5, 6, 8, 9, 12, 17, 18, 24, 25, 31, 32, 35, 36]
        features = [{**r, "market_features": r["market_features"][:15]+
                     [r["tactical_features"][i] for i in selected]+
                     [r["tactical_features"][i+39] for i in selected]+
                     r["tactical_matchup_features"]} for r in features]
    assert len(rows) == len({r["id"] for r in rows}) == 258 and len(folds) == 88
    y = np.array([r["label"] for r in rows])
    for n, metrics in summary["overall"].items():
        p = np.array([r["arms"][n] for r in rows])
        assert np.isfinite(p).all() and (p > 0).all()
        np.testing.assert_allclose(p.sum(axis=1), 1., atol=1e-12)
        pred = p.argmax(axis=1)
        assert int((y == pred).sum()) == metrics["hits"]
        assert round(float((y == pred).mean())*100, 4) == metrics["accuracy"]
        assert [[int(((y == a)&(pred == b)).sum()) for b in range(3)] for a in range(3)] == metrics["confusion_actual_rows"]
        assert round(float(-np.log(p[np.arange(258), y]).mean()), 6) == metrics["nll"]
        assert round(float(((p-np.eye(3)[y])**2).sum(axis=1).mean()), 6) == metrics["brier"]
    fi = {r["id"]: r for r in features}
    refits, inference_probes = 0, []
    for fold in folds:
        past = [r for r in features if r["league"] == fold["league"] and r["date"] < fold["date"]]
        targets = [r for r in rows if r["league"] == fold["league"] and r["date"] == fold["date"]]
        assert [r["id"] for r in past] == fold["training_ids"]
        for n, spec in specs.items():
            ps = predictor(past, [fi[r["id"]] for r in targets], spec)
            if summary["policy"].get("design") == "kernel":
                _, calibration = kernel_predict(past, [fi[r["id"]] for r in targets], spec)
                assert calibration == fold["calibration"][n]
                split = calibration["split_date"]
                assert [r["id"] for r in past if r["date"] < split] == calibration["training_ids"]
                assert [r["id"] for r in past if r["date"] >= split] == calibration["validation_ids"]
            np.testing.assert_allclose(ps, [r["arms"][n] for r in targets], atol=1e-11)
            for j, r in enumerate(targets):
                p, base = np.array(ps[j]), np.array(r["arms"]["round22_best"])
                np.testing.assert_allclose((p+base)/2, r["arms"][n+"_incumbent50"], atol=1e-11)
                cond = p[[0, 2]]/p[[0, 2]].sum()
                np.testing.assert_allclose([(1-base[1])*cond[0], base[1], (1-base[1])*cond[1]],
                                           r["arms"][n+"_incumbent_draw"], atol=1e-11)
            refits += 1
        if fold["league"] not in inference_probes:
            raw_targets = [fi[r["id"]] for r in targets]
            corrupted = [{**r, "label": (r["label"]+1)%3, "goals": [77, 88], "xg": [66, 99]}
                         for r in raw_targets]
            spec = next(iter(specs.values()))
            np.testing.assert_allclose(predictor(past, raw_targets, spec),
                                       predictor(past, corrupted, spec), atol=1e-12)
            inference_probes.append(fold["league"])
        print(fold["date"], fold["league"], "tactical refit PASS", flush=True)
    result = {"status": "PASS", "samples": len(rows), "arms": len(summary["overall"]),
              "raw_hash_and_identity_rows": 1433, "independent_team_statistics": 2866,
              "independent_tactical_states": 1433, "refits": refits,
              "target_and_future_statistics_roster_pollution": probes,
              "target_score_inference_pollution": inference_probes,
              "production_activation": False}
    receipt.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("source", "capture", "output", "receipt"):
        p.add_argument("--"+n, required=True)
    p.add_argument("--feature-source")
    a = p.parse_args()
    verify(Path(a.source).resolve(), Path(a.capture).resolve(), Path(a.output).resolve(), Path(a.receipt).resolve(),
           Path(a.feature_source).resolve() if a.feature_source else None)
