"""独立平局模型的日期隔离、概率与阈值业务合同。"""

from copy import deepcopy
from datetime import date, timedelta
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from domain.draw_classifier import (ARMS, choose_threshold, enrich, fit,
                                    outcome_probabilities, predict, route, walk)
from domain.draw_research import historical_features, market_features
sys.path.insert(0, str(Path(__file__).parent/"scripts"))
from validate_draw_classifier import binary_metrics, build_rows, paired, summary


class DrawClassifierTest(unittest.TestCase):
    def rows(self, n=60):
        rows = []
        for i in range(n):
            draw = i % 4 == 0
            values = {"market_gap": .02 if draw else .3,
                      "total_line": 2. if draw else 3.,
                      "handicap_depth": .0 if draw else .75,
                      "low_balanced": float(draw)}
            market = [.34,.32,.34] if draw else [.55,.2,.25]
            rows.append({"id": str(i), "league": "la_liga",
                         "date": (date(2026,8,1)+timedelta(days=i//2)).isoformat(),
                         "y": 1 if draw else 0, "market": market,
                         "final": [.5,.25,.25], "features": enrich(values, market)})
        return rows

    def test_fitting_excludes_same_day_future_and_other_leagues(self):
        rows = self.rows()
        cutoff = "2026-08-20"
        before = fit(rows, league="la_liga", cutoff=cutoff)
        changed = deepcopy(rows)
        for r in changed:
            if r["date"] >= cutoff:
                r["y"] = 1
                r["features"] = dict.fromkeys(ARMS["binary_joint"], 900.)
        changed.extend({**r, "league": "ligue_1", "y": 1} for r in rows)
        self.assertEqual(before, fit(changed, league="la_liga", cutoff=cutoff))
        self.assertEqual(before["training_n"], 38)
        self.assertLess(before["training_max_date"], cutoff)

    def test_training_needs_both_classes_and_minimum_sample(self):
        self.assertIsNone(fit(self.rows(29), league="la_liga", cutoff="2026-10-01"))
        rows = self.rows()
        for r in rows:
            r["y"] = 0
        self.assertIsNone(fit(rows, league="la_liga", cutoff="2026-10-01"))
        self.assertIsNone(fit(rows, league="ligue_1", cutoff="2026-10-01"))

    def test_learned_draw_can_exceed_half_without_class_oversampling(self):
        rows = self.rows(100)
        artifact = fit(rows, league="la_liga", cutoff="2026-10-01", arm="binary_market")
        qdraw = predict(rows[0]["features"], artifact, league="la_liga", cutoff="2026-10-01")
        qdecisive = predict(rows[1]["features"], artifact, league="la_liga", cutoff="2026-10-01")
        self.assertGreater(qdraw, .5)
        self.assertLess(qdecisive, .5)
        self.assertFalse(artifact["class_weighting"])
        self.assertEqual(artifact["training_draws"], 25)

    def test_predict_rejects_provenance_mismatch(self):
        a = fit(self.rows(), league="la_liga", cutoff="2026-10-01")
        for league, cutoff in (("ligue_1","2026-10-01"), ("la_liga","2026-10-02")):
            with self.assertRaisesRegex(ValueError, "provenance"):
                predict(self.rows()[0]["features"], a, league=league, cutoff=cutoff)
        a["training_max_date"] = "2026-10-01"
        with self.assertRaisesRegex(ValueError, "provenance"):
            predict({}, a, league="la_liga", cutoff="2026-10-01")

    def test_missing_and_nonfinite_features_do_not_become_fake_values(self):
        a = fit(self.rows(), league="la_liga", cutoff="2026-10-01")
        values = self.rows()[0]["features"]
        p = predict({**values, "goal_total": None}, a, league="la_liga", cutoff="2026-10-01")
        q = predict({**values, "goal_total": float("nan")}, a, league="la_liga", cutoff="2026-10-01")
        self.assertEqual(p, q)
        self.assertIsNone(values["goal_gap_total"])

    def test_binary_mass_preserves_conditional_decisive_ratio(self):
        p = outcome_probabilities(.6, [.6,.2,.2])
        self.assertAlmostEqual(sum(p), 1.)
        self.assertEqual(p[1], .6)
        self.assertAlmostEqual(p[0]/p[2], 3.)
        for q in (0.,1.,float("nan"),-1.):
            with self.assertRaises(ValueError):
                outcome_probabilities(q, [.5,.25,.25])
        with self.assertRaises(ValueError):
            outcome_probabilities(.6, [0.,1.,0.])

    def threshold_rows(self):
        rows = self.rows(30)
        for i, r in enumerate(rows):
            r.update(y=1 if i<10 else 0, binary_market_q=.6 if i<10 else .2,
                     binary_market=[.25,.6,.15] if i<10 else [.5,.2,.3])
        return rows

    def test_threshold_uses_prior_out_of_fold_predictions_only(self):
        rows = self.threshold_rows()
        result = choose_threshold(rows, league="la_liga", cutoff="2026-09-01", arm="binary_market")
        self.assertIsNotNone(result[0])
        poisoned = [{**r, "date": "2026-09-01", "y": 0, "binary_market_q": .99} for r in rows]
        other = [{**r,"league":"ligue_1","y":0} for r in rows]
        self.assertEqual(result, choose_threshold(rows+poisoned+other, league="la_liga",
                                                 cutoff="2026-09-01", arm="binary_market"))

    def test_threshold_abstains_when_precision_or_paired_gain_fails(self):
        rows = self.threshold_rows()
        self.assertIsNone(choose_threshold(rows[:24], league="la_liga",
                                           cutoff="2026-09-01", arm="binary_market")[0])
        for r in rows:
            r["binary_market_q"] = .8
            r["binary_market"] = [.1,.8,.1]
        self.assertIsNone(choose_threshold(rows, league="la_liga",
                                           cutoff="2026-09-01", arm="binary_market")[0])

    def test_risk_threshold_cannot_override_three_way_probability_rank(self):
        baseline = [.6,.2,.2]
        self.assertEqual(route(baseline, [.45,.4,.15], .35), baseline)
        self.assertEqual(route(baseline, [.2,.6,.2], None), baseline)
        self.assertEqual(route(baseline, [.2,.6,.2], .5), [.2,.6,.2])
        self.assertEqual(route([.2,.6,.2], [.1,.8,.1], .5), [.2,.6,.2])

    def test_walk_is_invariant_to_current_day_and_future_label_changes(self):
        rows = self.rows(76)
        before, folds = walk(rows)
        cutoff = "2026-08-30"
        modified = deepcopy(rows)
        for r in modified:
            if r["date"] >= cutoff:
                r["y"] = 2
        after, _ = walk(modified)
        a = {r["id"]: {k:v for k,v in r.items() if k!="y"} for r in before if r["date"]<=cutoff}
        b = {r["id"]: {k:v for k,v in r.items() if k!="y"} for r in after if r["date"]<=cutoff}
        self.assertEqual(a,b)
        for fold in folds:
            for artifact in fold["artifacts"].values():
                self.assertLess(artifact["training_max_date"], fold["date"])
            for threshold in fold["thresholds"].values():
                if threshold.get("max_date"):
                    self.assertLess(threshold["max_date"], fold["date"])

    def test_historical_features_exclude_future_scores_and_xg(self):
        history = {t:[{"date":f"2026-08-{i:02}", "gf":1,"ga":1,"xf":1.2,"xa":1.}
                      for i in range(1,12)] for t in ("H","A")}
        before = historical_features(history, history, "H","A","2026-08-10")
        after = deepcopy(history)
        for rows in after.values():
            for r in rows:
                if r["date"]>="2026-08-10":
                    r.update(gf=30,ga=0,xf=40.,xa=0.)
        self.assertEqual(before, historical_features(after,after,"H","A","2026-08-10"))

    def test_same_company_line_changes_do_not_compare_different_line_water(self):
        snapshot = self.snapshot()
        row = {"company":"A", "initial":{"line":2.5,"under":1.8,"over":2.,"format":"decimal"},
               "final":{"line":2.25,"under":1.1,"over":7.,"format":"decimal"}}
        snapshot["大小球"]["companies"] = [row]
        _, f, audit = market_features(snapshot)
        self.assertEqual(f["total_line_drop"],.25)
        self.assertIsNone(f["under_support_change"])
        self.assertEqual(audit["totals"]["same_line_water_companies"],0)

    def snapshot(self):
        return {"欧赔":{"initial":{"home":2.4,"draw":3.,"away":3.},
                        "final":{"home":2.4,"draw":3.,"away":3.}},
                "亚值":{"initial":{"handicap_value":-.25,"home_water":1.9,"away_water":1.9},
                        "final":{"handicap_value":-.25,"home_water":1.9,"away_water":1.9}},
                "大小球":{"initial":{"line":2.5,"over":1.9,"under":1.9},
                          "final":{"line":2.5,"over":1.9,"under":1.9}}}

    def test_binary_ranking_handles_ties_and_paired_unchanged_fails(self):
        rows = [{"date":"2026-08-01","y":1,"binary_market_q":.4},
                {"date":"2026-08-02","y":0,"binary_market_q":.4}]
        m = binary_metrics(rows,"binary_market")
        self.assertEqual(m["auc"],.5)
        self.assertEqual(m["average_precision"],.5)
        reversed_metrics = binary_metrics(list(reversed(rows)),"binary_market")
        self.assertEqual(m["auc"], reversed_metrics["auc"])
        self.assertEqual(m["average_precision"], reversed_metrics["average_precision"])
        r = [{"date":"2026-08-01","y":1,"final":[.3,.4,.3],"binary_market":[.3,.4,.3]}]
        self.assertFalse(paired(r,"binary_market","final")["passed"])
        self.assertEqual(summary([])["outcomes"]["final"]["n"],0)

    def test_sample_loader_excludes_postmatch_capture_and_incomplete_markets(self):
        from validate_draw_classifier import LEAGUES
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            jobs, matches = [], []
            for i in range(3):
                record = {"match_id":str(i),"league":"la_liga","date":"2026-08-15",
                          "home":"H","away":"A","actual":"1-1","prematch_capture":i!=1,
                          "captured_at":"2026-08-15T10:00"}
                snapshot = self.snapshot()
                if i==2:
                    snapshot.pop("大小球")
                jobs.append({"record":record,"after":snapshot})
                matches.append({"record":record,"arms":{"after":{"core":
                                {"final_probabilities":{"home_win":.4,"draw":.3,"away_win":.3}}}}})
            inputs = root/"inputs.json.gz"
            with gzip.open(inputs,"wt") as stream:
                json.dump({"jobs":jobs},stream)
            for league in LEAGUES:
                with gzip.open(root/f"latest_{league}.json.gz","wt") as stream:
                    json.dump({"matches":matches if league=="la_liga" else []},stream)
            with patch("validate_draw_classifier.ConditionalOutcomeService.dataset",
                       return_value=([],{},{})), \
                    patch("validate_draw_classifier.load_team_alias_map",return_value={}):
                rows, excluded = build_rows(root,inputs,"2026-10-01")
            self.assertEqual([r["id"] for r in rows],["0"])
            self.assertEqual(excluded,{"postmatch_capture":1,"three_market_gate":1})


if __name__ == "__main__":
    unittest.main()
