"""Fixed-market controls exclude postkickoff quotes and preserve target isolation."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.research.research_selection_diagnostics import analyze, metrics, main
from domain.market_devig import power
from test_decision_integration import market


def row():
    snapshot = market()
    quote = [1.5, 3.4, 5.]
    snapshot["欧赔"]["final"] = dict(zip(("home", "draw", "away"), quote))
    return {"id": "target", "league": "la_liga", "date": "2026-11-08",
            "kickoff": "2026-11-08T22:00:00+08:00", "market_snapshot": snapshot,
            "market_prior": power(quote), "label": 1, "maximum_dependency_date": "2026-11-07"}


class SelectionDiagnosticsTest(unittest.TestCase):
    def test_analyze_threshold_cross_preserves_top1_and_no_training(self):
        source = row()
        original = deepcopy(source)
        result = analyze([source])
        self.assertEqual(source, original)
        self.assertEqual(result["rows"], 1)
        self.assertTrue(result["evaluated"][0]["draw_threshold_cross"])
        self.assertEqual(result["folds"][0]["training_ids"], [])
        self.assertFalse(result["production_activation"])
        self.assertFalse(result["model_accuracy_improvement_claimed"])
        self.assertEqual(result["summary"]["all"]["model_prior_power_max_error"], 0.)

    def test_analyze_kickoff_capture_and_missing_markets_are_excluded(self):
        for edit in (
                lambda r: r["market_snapshot"].update(captured_at=r["kickoff"]),
                lambda r: r["market_snapshot"].pop("大小球"),
                lambda r: r["market_snapshot"].update(captured_at="invalid")):
            source = row()
            edit(source)
            result = analyze([source])
            self.assertEqual(result["rows"], 0)
            self.assertEqual(len(result["excluded"]), 1)

    def test_analyze_same_day_history_and_duplicates_are_rejected(self):
        source = row()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            analyze([source, deepcopy(source)])
        source["maximum_dependency_date"] = source["date"]
        with self.assertRaisesRegex(ValueError, "history_conflict"):
            analyze([source])

    def test_metrics_label_poison_changes_scores_without_changing_probabilities(self):
        source = row()
        a = analyze([source])
        source["label"] = 0
        b = analyze([source])
        self.assertEqual(a["evaluated"][0]["arms"], b["evaluated"][0]["arms"])
        self.assertNotEqual(metrics(a["evaluated"])["power"]["hits"],
                            metrics(b["evaluated"])["power"]["hits"])

    def test_main_persists_verified_artifact_and_refuses_overwrite(self):
        with TemporaryDirectory() as folder:
            source, output = Path(folder)/"input.json", Path(folder)/"output.json"
            source.write_text(json.dumps([row()]))
            main(source, output)
            saved = json.loads(output.read_text())
            self.assertEqual(saved["verification"]["status"], "PASS")
            with self.assertRaisesRegex(ValueError, "output_invalid"):
                main(source, output)
