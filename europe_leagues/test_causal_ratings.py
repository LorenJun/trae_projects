"""Dated actual results are independent of mutable current player strength."""

import unittest
from domain.causal_ratings import rebuild_dated_ratings


def row(day,score="1-0"):
    return {"league":"serie_a","match_date":day,"home_team":"A","away_team":"B","score_text":score}


class TestCausalRatings(unittest.TestCase):
    def test_future_and_same_day_cannot_change_prior_ratings(self):
        before = rebuild_dated_ratings([row("2026-05-01")],league="serie_a",cutoff="2026-05-02")
        after = rebuild_dated_ratings(
            [row("2026-05-01"),row("2026-05-02","0-9"),row("2026-05-03","0-9")],
            league="serie_a",cutoff="2026-05-02")
        self.assertEqual(before,after)
        self.assertGreater(before[0]["A"]["elo"],1500)
        self.assertLess(before[0]["B"]["elo"],1500)
        self.assertEqual(before[0]["A"]["history_cutoff_exclusive"],"2026-05-02")

    def test_repeated_records_are_deduplicated(self):
        one = rebuild_dated_ratings([row("2026-05-01")],league="serie_a",cutoff="2026-05-02")
        repeated = rebuild_dated_ratings([row("2026-05-01")]*3,league="serie_a",cutoff="2026-05-02")
        self.assertEqual(one,repeated)
        self.assertEqual(one[1]["fixtures"],1)

    def test_conflicting_outcomes_are_excluded(self):
        ratings,audit = rebuild_dated_ratings(
            [row("2026-05-01","1-0"),row("2026-05-01","0-1")],
            league="serie_a",cutoff="2026-05-02")
        self.assertEqual(ratings,{})
        self.assertEqual(audit["conflicting_fixtures_excluded"],1)

    def test_bad_scores_and_other_leagues_are_excluded(self):
        other = {**row("2026-05-01"),"league":"la_liga"}
        ratings,audit = rebuild_dated_ratings(
            [row("2026-05-01","待定"),row("2026-05-01","-1-0"),other],
            league="serie_a",cutoff="2026-05-02")
        self.assertEqual(ratings,{})
        self.assertEqual(audit["fixtures"],0)

    def test_history_order_does_not_change_rebuild(self):
        rows = [row("2026-05-01"),row("2026-05-03","0-2")]
        self.assertEqual(
            rebuild_dated_ratings(rows,league="serie_a",cutoff="2026-05-04"),
            rebuild_dated_ratings(list(reversed(rows)),league="serie_a",cutoff="2026-05-04"))


if __name__ == "__main__":
    unittest.main()
