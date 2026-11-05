import math
import unittest

from domain.market_devig import devig, power, proportional, shin

TRUE = [0.52, 0.26, 0.22]


class MarketDevigTest(unittest.TestCase):
    def assertProbs(self, got, want, places=9):
        self.assertAlmostEqual(sum(got), 1.0, places=12)
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, places=places)

    def test_proportional_recovers_uniform_margin(self):
        odds = [1/(p*1.06) for p in TRUE]
        self.assertProbs(proportional(odds), TRUE)

    def test_power_recovers_power_margin(self):
        k = 1.08
        odds = [1/(p**(1/k)) for p in TRUE]
        self.assertProbs(power(odds), TRUE)

    def test_shin_recovers_insider_margin(self):
        z = 0.03
        root = sum(math.sqrt((1-z)*p*p+z*p) for p in TRUE)
        odds = [1/(root*math.sqrt((1-z)*p*p+z*p)) for p in TRUE]
        self.assertProbs(shin(odds), TRUE)

    def test_fair_book_is_identity_for_all_methods(self):
        odds = [1/p for p in TRUE]
        for m in ("proportional", "power", "shin"):
            self.assertProbs(devig(odds, m), TRUE, places=12)

    def test_power_and_shin_shift_margin_to_longshot(self):
        odds = [1.45, 4.2, 7.5]
        prop, pw, sh = proportional(odds), power(odds), shin(odds)
        self.assertGreater(pw[0], prop[0])
        self.assertGreater(sh[0], prop[0])
        self.assertLess(pw[2], prop[2])

    def test_rejects_invalid_input(self):
        for bad in ([1.0, 2.0, 3.0], [2.0, float("nan"), 3.0], [2.0]):
            with self.assertRaises(ValueError):
                proportional(bad)
        with self.assertRaises(ValueError):
            devig([2.0, 3.0, 4.0], "unknown")


if __name__ == "__main__":
    unittest.main()
