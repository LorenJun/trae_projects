"""研究增强前固定旧数学基线与北京同日隔离，避免新旧指标混用。"""
from copy import deepcopy
import math
import unittest

from domain.research_walkforward import documents, fit, infer, transformed, tune
from scripts.research_native_walkforward import queue


class ResearchWalkforwardTest(unittest.TestCase):
    def history(self):
        return {"dates": [
            {"id": str(i), "datetime": f"2026-09-{i:02d} 12:00:00",
             "isResult": True, "h": {"id": "1", "title": "A"},
             "a": {"id": "2", "title": "B"}, "xG": {"h": "1.2", "a": ".8"},
             "goals": {"h": "1", "a": "1"}}
            for i in range(1, 6)]}

    def test_queue_same_beijing_day_is_not_team_history(self):
        document = self.history()
        document["dates"].append({**document["dates"][0], "id": "same-day",
            "datetime": "2026-09-04 01:00:00", "xG": {"h": "500", "a": "400"}})
        _, usable, _ = queue(document, league="la_liga", cutoff="2026-09-06")
        target = next(r for r in usable if r["id"] == "4")
        self.assertEqual(target["history_ids"]["home"], ["1", "2", "3"])
        for actual, expected in zip(target["features"], [1.2, .8, .8, 1.2]):
            self.assertAlmostEqual(actual, expected, places=14)

    def test_queue_current_result_changes_neither_current_features_nor_history(self):
        original = self.history()
        changed = deepcopy(original)
        changed["dates"][3]["xG"] = {"h": "1000", "a": "2000"}
        changed["dates"][3]["goals"] = {"h": "9", "a": "0"}
        outputs = [queue(d, league="la_liga", cutoff="2026-09-06")[1]
                   for d in (original, changed)]
        targets = [next(r for r in rows if r["id"] == "4") for rows in outputs]
        self.assertEqual(targets[0]["features"], targets[1]["features"])
        self.assertEqual(targets[0]["history_ids"], targets[1]["history_ids"])
        self.assertNotEqual(targets[0]["label"], targets[1]["label"])

    def test_queue_utc_day_change_uses_beijing_cutoff(self):
        document = self.history()
        document["dates"][4]["datetime"] = "2026-09-04 18:00:00"
        finished, _, excluded = queue(document, league="la_liga", cutoff="2026-09-05")
        self.assertNotIn("5", [r["id"] for r in finished])
        self.assertTrue(any(r["id"] == "5" and r["reason"] == "as_of_same_day_or_future"
                            for r in excluded))

    def test_fit_documents_infer_keep_feature_standardization_and_fusion_math(self):
        rows = [{"id": str(i), "label": i % 3,
                 "features": [1 + i / 20, .8, 1.5 - i / 30, 1.1]} for i in range(12)]
        fitted = fit(rows)
        row = rows[5]
        base = infer(documents(fitted, 1., 1.), row)
        expected = transformed({"model_prob": base, "prior": fitted["prior"]}, .65, 1.5)
        actual = infer(documents(fitted, .65, 1.5), row)
        for a, b in zip(expected, actual):
            self.assertAlmostEqual(a, b, places=14)
        self.assertAlmostEqual(sum(actual), 1)
        self.assertEqual(fitted["training_ids"], [r["id"] for r in rows])
        self.assertEqual(fitted["scales"][1], .1)

    def test_tune_small_oof_keeps_fixed_defaults_and_sufficient_oof_keeps_draw_information(self):
        previous = [{"model_prob": [.2, .6, .2], "prior": [.5, .2, .3],
                     "label": 1, "fitted_weight": 1.} for _ in range(12)]
        self.assertEqual(tune(previous[:11], [], league="la_liga")[:2], (1., 1.))
        weight, temperature, _ = tune(previous, previous, league="la_liga")
        self.assertEqual(weight, 1.)
        self.assertLessEqual(temperature, 1.)

    def test_temperature_changes_probability_sharpness_but_never_direction(self):
        row = {"model_prob": [.2, .42, .38], "prior": [.45, .25, .3]}
        for temperature in [.6, 1., 1.5, 3.]:
            p = transformed(row, 1., temperature)
            self.assertEqual(max(range(3), key=lambda i: p[i]), 1)
            self.assertTrue(all(math.isfinite(v) and v > 0 for v in p))
            self.assertAlmostEqual(sum(p), 1.)


if __name__ == "__main__":
    unittest.main()
