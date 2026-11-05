"""独立核对跨季目标研究与完整原生历史的分母、概率、时间依赖。"""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.verify_change_direction import check_metrics
from scripts.research_change_adjusted_state import build_features as adjusted_features
from scripts.research_change_process import build_features as process_features


def run(round5, round9, round10, output, round11=None):
    round5, round9, round10, output = [Path(p).resolve()
                                     for p in (round5, round9, round10, output)]
    original = json.loads((round5/"predictions.json").read_text())
    expected = {r["id"]: r for r in original}
    report = {"scope": "posthoc_research_not_online_acceptance", "rounds": {}}
    for directory in (round9, round10):
        rows = json.loads((directory/"predictions.json").read_text())
        summary = json.loads((directory/"summary.json").read_text())
        assert len(rows) == len({r["id"] for r in rows}) == 258
        assert {r["id"] for r in rows} == set(expected)
        for r in rows:
            for field in ("label", "goals", "date", "league"):
                assert r[field] == expected[r["id"]][field]
            for p in r["arms"].values():
                assert np.isfinite(p).all() and min(p) >= 0 and abs(sum(p)-1) < 1e-10
        for arm, metrics in summary["overall"].items():
            check_metrics(rows, arm, metrics)
            for league, arms in summary["by_league"].items():
                check_metrics([r for r in rows if r["league"] == league], arm, arms[arm])
            for month, arms in summary["by_month"].items():
                check_metrics([r for r in rows if r["date"][:7] == month], arm, arms[arm])
        features = json.loads(((round5 if directory == round9 else round10)/"features.json").read_text())
        folds = json.loads((directory/"folds.json").read_text())
        assert len(folds) == 88
        for fold in folds:
            assert set(fold["training_ids"]) == {r["id"] for r in features
                if r["league"] == fold["league"] and r["date"] < fold["date"]}
            assert fold["maximum_training_date"] < fold["date"]
        for p, digest in json.loads((directory/"source_hashes.json").read_text()).items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
        report["rounds"][directory.name] = {
            "samples": 258, "arms": len(summary["overall"]), "folds": len(folds),
            "training_features": len(features), "metrics_and_dependencies": "PASS"}
        if directory == round9:
            from scripts.research_change_transfer_objective import fit_predict, SPECS
            checks = []
            for league in sorted({r["league"] for r in rows}):
                day = max(r["date"] for r in rows if r["league"] == league)
                past = [r for r in features if r["league"] == league and r["date"] < day]
                saved = {r["id"]: r for r in rows}
                targets = [r for r in features if r["league"] == league and r["date"] == day
                           and r["id"] in saved]
                for name in ("rbf_w2.0_c3.0", "selected10_w0.25"):
                    probabilities, selected = fit_predict(past, targets, SPECS[name])
                    for r, p in zip(targets, probabilities):
                        np.testing.assert_allclose(p, saved[r["id"]]["arms"][name], rtol=0, atol=1e-12)
                    fold = next(f for f in folds if f["league"] == league and f["date"] == day)
                    assert selected == fold["selected_features"][name]
                checks.append({"league": league, "date": day, "status": "PASS"})
            report["round9_refit_checks"] = checks
    raw = json.loads((round10/"raw.json").read_text())
    actual = json.loads((round10/"features.json").read_text())
    ri, ai = {r["id"]: r for r in raw}, {r["id"]: r for r in actual}
    assert len(ri) == len(raw)
    ready = []
    for r in raw:
        gap = 2 if r["season"] == "2025" else 1
        cutoff = (datetime.fromisoformat(r["date"])-timedelta(days=gap)).date().isoformat()
        past = [q for q in raw if q["league"] == r["league"] and q["season"] == r["season"]
                and q["date"] <= cutoff]
        if min(sum(t in (q["home_id"], q["away_id"]) for q in past)
               for t in (r["home_id"], r["away_id"])) >= 3:
            ready.append(r)
    recomputed = process_features(raw, adjusted_features(raw, ready))
    assert set(ai) == {r["id"] for r in recomputed}
    for r in recomputed:
        np.testing.assert_allclose(r["change_features"], ai[r["id"]]["change_features"],
                                   rtol=0, atol=1e-12)
        deps = set(r["adjusted_dependency_ids"])
        gap = 2 if r["season"] == "2025" else 1
        for qid in deps:
            q = ri[qid]
            assert q["league"] == r["league"] and q["season"] == r["season"]
            assert (datetime.fromisoformat(r["date"])-datetime.fromisoformat(q["date"])).days >= gap
        for side, ids in enumerate(r["process_dependency_ids"]):
            team = r[("home_id", "away_id")[side]]
            assert set(ids) == {qid for qid in deps
                                if team in (ri[qid]["home_id"], ri[qid]["away_id"])}
    natives = [r for r in raw if r["season"] == "2025"]
    for r in natives:
        dt = datetime.fromisoformat(r["kickoff"]).replace(tzinfo=ZoneInfo("UTC"))
        assert r["date"] == dt.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
        assert r["home_id"].isdigit() and r["away_id"].isdigit()
    from scripts.research_native_walkforward import LEAGUES
    for code, league in LEAGUES.items():
        payload = json.loads((round5/(code+"_2025.raw")).read_text())
        fixtures = {str(m["id"]): m for m in payload["dates"] if m["isResult"]}
        selected = [r for r in natives if r["league"] == league]
        assert len(selected) == len(fixtures)
        for r in selected:
            m = fixtures[r["id"].rsplit(":", 1)[1]]
            assert [r["home_id"], r["away_id"]] == [str(m[s]["id"]) for s in ("h", "a")]
            assert r["goals"] == [int(m["goals"][s]) for s in ("h", "a")]
            np.testing.assert_allclose(r["xg"], [float(m["xG"][s]) for s in ("h", "a")],
                                       rtol=0, atol=1e-12)
            for j, s in enumerate(("h", "a")):
                h = payload["teams"][m[s]["id"]]["history"][r["native_history_pointers"][j]]
                assert h["date"] == m["datetime"] and h["h_a"] == s
                assert [h["scored"], h["missed"]] == [r["goals"][j], r["goals"][1-j]]
                np.testing.assert_allclose([h["xG"], h["xGA"]],
                                           [r["xg"][j], r["xg"][1-j]], rtol=0, atol=1e-5)
                stats = [h["npxG"], h["npxGA"],
                    np.log1p(h["ppda"]["att"]/max(1, h["ppda"]["def"])),
                    np.log1p(h["ppda_allowed"]["att"]/max(1, h["ppda_allowed"]["def"])),
                    h["deep"], h["deep_allowed"], h["xpts"],
                    (h["xG"]-h["npxG"])/max(.1, h["xG"])]
                np.testing.assert_allclose(r["process_statistics"][j], stats, rtol=0, atol=1e-12)
    mutations = []
    for league in sorted({r["league"] for r in actual}):
        day = max(r["date"] for r in actual if r["league"] == league and r["season"] == "2026")
        targets = [r for r in ready if r["league"] == league and r["date"] == day]
        polluted = deepcopy(raw)
        for r in polluted:
            if r["date"] >= day:
                r.update(xg=[99., 88.], goals=[80, 90], label=2,
                         process_statistics=[[99.]*8, [88.]*8])
        computed = process_features(polluted, adjusted_features(polluted, targets))
        for r in computed:
            np.testing.assert_allclose(r["change_features"], ai[r["id"]]["change_features"],
                                       rtol=0, atol=1e-12)
        mutations.append({"league": league, "date": day, "targets": len(targets), "status": "PASS"})
    if round11:
        from scripts.research_change_draw_transition import build_features as draw_features
        directory = Path(round11).resolve()
        features = json.loads((directory/"features.json").read_text())
        fi = {r["id"]: r for r in features}
        assert set(fi) == set(ai)
        for r in draw_features(raw, actual):
            np.testing.assert_allclose(r["draw_transition_features"],
                fi[r["id"]]["draw_transition_features"], rtol=0, atol=1e-12)
            assert set(r["transition_dependency_ids"]) == (
                set(r["process_dependency_ids"][0]) | set(r["process_dependency_ids"][1]))
        rows = json.loads((directory/"predictions.json").read_text())
        summary = json.loads((directory/"summary.json").read_text())
        assert len(rows) == 258 and {r["id"] for r in rows} == set(expected)
        for arm, metric in summary["overall"].items():
            check_metrics(rows, arm, metric)
            for league, arms in summary["by_league"].items():
                check_metrics([r for r in rows if r["league"] == league], arm, arms[arm])
            for month, arms in summary["by_month"].items():
                check_metrics([r for r in rows if r["date"][:7] == month], arm, arms[arm])
        folds = json.loads((directory/"folds.json").read_text())
        assert len(folds) == 88
        for fold in folds:
            assert set(fold["training_ids"]) == {r["id"] for r in features
                if r["league"] == fold["league"] and r["date"] < fold["date"]}
            assert fold["maximum_training_date"] < fold["date"]
        for check in mutations:
            polluted = deepcopy(raw)
            for r in polluted:
                if r["date"] >= check["date"]:
                    r.update(xg=[99., 88.], goals=[80, 90], label=2)
            targets = [r for r in actual if r["league"] == check["league"]
                       and r["date"] == check["date"]]
            for r in draw_features(polluted, targets):
                np.testing.assert_allclose(r["draw_transition_features"],
                    fi[r["id"]]["draw_transition_features"], rtol=0, atol=1e-12)
            check["draw_transition_mutation"] = "PASS"
        for p, digest in json.loads((directory/"source_hashes.json").read_text()).items():
            assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
        report["rounds"][directory.name] = {"samples": 258, "arms": len(summary["overall"]),
            "folds": len(folds), "training_features": len(features),
            "metrics_and_dependencies": "PASS"}
    report.update(status="PASS", recomputed_features=len(actual), native_old_rows=len(natives),
                  raw_rows=len(raw), mutations=mutations, time_violations_detected=0)
    assert not output.exists() and output.parent.is_dir()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("round5", "round9", "round10", "output"):
        p.add_argument("--"+n, required=True)
    p.add_argument("--round11")
    a = p.parse_args()
    run(a.round5, a.round9, a.round10, a.output, a.round11)
