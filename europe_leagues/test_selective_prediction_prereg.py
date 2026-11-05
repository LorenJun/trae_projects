import json
import tempfile
import unittest
from pathlib import Path

from scripts.research import research_selective_prereg as sp


def row(i, date, conf, label, frozen="2026-11-05T10:00:00", kickoff="2026-11-05T19:00:00"):
    rest = (1-conf)/2
    p = [conf, rest, rest]
    return {"id": str(i), "date": date, "frozen_at": frozen, "kickoff": kickoff,
            "market_gate_passed": True, "complete_chain": p, "r0": p, "label": label}


class SelectivePreregTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)/"prereg"

    def tearDown(self):
        self.tmp.cleanup()

    def test_register_is_write_once_and_tamper_evident(self):
        sp.register(self.out)
        with self.assertRaises(SystemExit):
            sp.register(self.out)
        reg = self.out/"registration.json"
        self.assertEqual(sp.load_registration(self.out)["id"], sp.REGISTRATION["id"])
        reg.chmod(0o644)
        reg.write_text(reg.read_text().replace("0.4", "0.5"))
        with self.assertRaises(SystemExit):
            sp.load_registration(self.out)

    def test_threshold_uses_only_earlier_dates_and_shadow_scores(self):
        history = [{"date": "2026-10-01", "complete_chain": [0.4+i/100, 0.3, 0.3-i/100]}
                   for i in range(30)]
        ledger = [row(1, "2026-11-05", 0.60, 0), row(2, "2026-11-05", 0.41, 1)]
        rep = sp.evaluate(sp.REGISTRATION, history, ledger)
        self.assertEqual((rep["acted"], rep["hits"], rep["abstained"]), (1, 1, 1))
        self.assertEqual(rep["abstained_shadow_accuracy"], 0.0)
        # A same-day very confident row must not shift the cut for that day.
        same_day = ledger+[row(3, "2026-11-05", 0.99, 0)]
        self.assertEqual(sp.evaluate(sp.REGISTRATION, history, same_day)["abstained"], 1)

    def test_rows_frozen_after_kickoff_or_before_registration_are_invalid(self):
        history = [{"date": "2026-10-01", "complete_chain": [0.5, 0.3, 0.2]}]*30
        ledger = [row(1, "2026-11-05", 0.6, 0, frozen="2026-11-05T20:00:00"),
                  row(2, "2026-10-20", 0.6, 0, frozen="2026-10-20T10:00:00",
                      kickoff="2026-10-20T19:00:00")]
        rep = sp.evaluate(sp.REGISTRATION, history, ledger)
        self.assertEqual((rep["valid"], rep["invalid"], rep["verdict"]), (0, 2, "COLLECTING"))

    def test_futility_stop_at_checkpoint(self):
        history = [{"date": "2026-10-01", "complete_chain": [0.5, 0.3, 0.2]}]*30
        ledger = [row(i, "2026-11-05", 0.6, 0 if i % 2 else 1) for i in range(50)]
        self.assertEqual(sp.evaluate(sp.REGISTRATION, history, ledger)["verdict"], "STOP_FUTILITY")

    def test_wilson_interval(self):
        lo, hi = sp.wilson(95, 145)
        self.assertAlmostEqual(lo, 0.5743, places=3)
        self.assertAlmostEqual(hi, 0.7273, places=3)


if __name__ == "__main__":
    unittest.main()
