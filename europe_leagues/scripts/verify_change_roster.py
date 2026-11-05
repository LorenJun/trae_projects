"""独立复算历史阵容窗口与全量逐日预测，不使用目标出场信息。"""
import argparse
from collections import defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_roster import NAMES, SPECS, DEFAULTS
from scripts.research_change_shots import normalize
from scripts.research_change_opponent_style import fit_predict
from scripts.verify_change_direction import check_metrics
from scripts.research_change_shot_draw import fit_predict as draw_fit_predict, SPECS as DRAW_SPECS


def scalar_leaf(players, previous, available=True, conflict_free=True):
    minutes = {str(p["player_id"]): float(p["time"]) for p in players}
    denominator = sum(max(minutes.get(pid, 0), previous.get(pid, 0))
                      for pid in set(minutes) | set(previous))
    retention = sum(min(minutes.get(pid, 0), previous.get(pid, 0))
                    for pid in set(minutes) | set(previous))/denominator if previous else .5
    def conc(values):
        total = sum(values)
        return sum(v*v for v in values)/(total*total) if total else 0.
    def col(name):
        return [float(p[name]) if p[name] is not None else float("nan") for p in players]
    total = sum(minutes.values())
    result = [
        conc(list(minutes.values())), retention, conc(col("shots")), conc(col("xG")),
        conc(col("key_passes")), sum(col("key_passes")), sum(col("xA")),
        sum(col("xGChain")), sum(col("xGBuildup")),
        sum(float(p["time"]) for p in players if p["position"] == "Sub")/total,
        sum(col("red_card")),
        sum(float(p["time"]) for p in players if "F" in p["position"])/total,
        sum(float(p["time"]) for p in players if "D" in p["position"])/total,
        float(available), float(conflict_free)]
    if not available:
        for i in (3, 4, 5, 6, 7, 8):
            result[i] = None
    return result, minutes


def run(capture, source, current, output):
    capture, source, current, output = map(
        lambda p: Path(p).resolve(), (capture, source, current, output))
    raw = json.loads((capture/"enriched_raw.json").read_text())
    features = json.loads((current/"features.json").read_text())
    audit = json.loads((capture/"capture_audit.json").read_text())
    history = defaultdict(list)
    docs = {}
    for q in sorted(raw, key=lambda r: (r["date"], r["id"])):
        p = capture/(q["id"].split(":")[-1]+".raw")
        assert hashlib.sha256(p.read_bytes()).hexdigest() == audit["records"][q["id"]]["sha256"]
        doc = json.loads(p.read_bytes())
        doc["_roster_conflicts"] = {}
        for key in ("h", "a"):
            grouped = defaultdict(list)
            for player in doc["rosters"][key].values():
                grouped[str(player["player_id"])].append(player)
            conflicts = []
            for players in grouped.values():
                for field in ("time", "shots", "xG", "key_passes", "xA", "xGChain",
                              "xGBuildup", "position", "red_card", "team_id", "h_a"):
                    original = [p[field] for p in players]
                    if len(set(original)) > 1:
                        assert field in ("key_passes", "xA", "xGChain", "xGBuildup")
                        conflicts.append(field)
                        for player in players:
                            player[field] = None
            doc["_roster_conflicts"][key] = conflicts
        docs[q["id"]] = normalize(doc)[0]
        for s, team in enumerate((q["home_id"], q["away_id"])):
            history[q["league"], team].append((q, s))
    for r in features:
        gap = 2 if r["season"] == "2025" else 1
        expected_sides, deps = [], set()
        for side, team in enumerate((r["home_id"], r["away_id"])):
            tail = [(q, s) for q, s in history[r["league"], team]
                    if (date.fromisoformat(r["date"])-date.fromisoformat(q["date"])).days >= gap][-17:]
            previous, observations = {}, []
            for q, s in tail:
                v, previous = scalar_leaf(list(
                    docs[q["id"]]["rosters"][("h", "a")[s]].values()), previous,
                    bool(q["shot_statistics"][s][-1]),
                    not docs[q["id"]]["_roster_conflicts"][("h", "a")[s]])
                v = [None if value is None or np.isnan(value) else value for value in v]
                observations.append(v)
                deps.add(q["id"])
            observations = observations[-16:]
            columns = list(zip(*observations))
            base, recent = [], []
            for i, c in enumerate(columns):
                known = [v for v in c if v is not None]
                b = sum(known)/len(known) if known else DEFAULTS[i]
                base.append(b)
                recent_known = [v for v in c[-3:] if v is not None]
                recent.append((sum(recent_known)+3*b)/(len(recent_known)+3)-b)
            venue = []
            for i, b in enumerate(base):
                values = [v[i] for v, (_, s) in zip(observations, tail[-16:])
                          if s == side and v[i] is not None]
                venue.append((sum(values)+3*b)/(len(values)+3)-b)
            expected_sides.append(base+recent+venue)
        h, a = expected_sides
        expected = [x-y for x, y in zip(h, a)]+[
            (x+y)/2 for x, y in zip(h[:len(NAMES)], a[:len(NAMES)])]
        np.testing.assert_allclose(expected, r["roster_features"], rtol=0, atol=1e-10)
        assert deps == set(r["roster_dependency_ids"])
    print(len(features), "independent historical roster reconstruction PASS", flush=True)
    rows = json.loads((current/"predictions.json").read_text())
    before = json.loads((source/"predictions.json").read_text())
    fi, oi = ({r["id"]: r for r in records} for records in (features, before))
    assert len(rows) == len({r["id"] for r in rows}) == 258
    assert {r["id"] for r in rows} == set(oi)
    for r in rows:
        assert all(r[k] == oi[r["id"]][k] for k in ("date", "league", "label", "goals"))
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
        past = [r for r in features if r["league"] == f["league"] and r["date"] < f["date"]]
        assert set(f["training_ids"]) == {r["id"] for r in past}
        assert f["maximum_training_date"] < f["date"]
        targets = [r for r in rows if r["league"] == f["league"] and r["date"] == f["date"]]
        def adapt(r):
            return {**r, "style_features": r["style_features"]+r["roster_features"]}
        for n, spec in SPECS.items():
            p = fit_predict([adapt(r) for r in past],
                            [adapt(fi[r["id"]]) for r in targets], spec)
            np.testing.assert_allclose(p, [r["arms"][n] for r in targets], rtol=0, atol=1e-12)
        def draw_adapt(r):
            return {**r, "shot_features": r["shot_features"]+
                    np.abs(r["roster_features"]).tolist()}
        for n, base in (("roster_draw_linear03", "shot_draw_linear03"),
                        ("roster_draw_rbf1", "shot_draw_rbf1")):
            values = draw_fit_predict([draw_adapt(r) for r in past],
                [draw_adapt(fi[r["id"]]) for r in targets], DRAW_SPECS[base])
            np.testing.assert_allclose(values, [r["arms"][n+"_native"][1] for r in targets],
                                       rtol=0, atol=1e-12)
        print(f["date"], f["league"], "roster refits PASS", flush=True)
    for p, digest in json.loads((current/"source_hashes.json").read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
    report = {"status": "PASS", "independent_feature_rows": len(features),
              "samples": len(rows), "folds": len(folds),
              "refits": len(folds)*(len(SPECS)+2), "arms": len(summary["overall"]),
              "scope": "posthoc_research_not_online_acceptance"}
    assert output.parent.is_dir() and not output.exists()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("capture", "source", "current", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.capture, a.source, a.current, a.output)
