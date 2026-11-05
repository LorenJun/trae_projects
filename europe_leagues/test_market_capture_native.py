"""公司变化原文和多公司消费链的独立校验。"""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch
import hashlib
import unittest

from domain.market_capture import (attach_captured_chain, decode_quote_history,
                                   reconstruct_snapshot_capture, first_seen_reference,
                                   decode_current_quotes)
from domain.market_chain import assess_market_chain
from test_v2_contracts import qualified_fixture


class NativeMarketCaptureTest(unittest.TestCase):
    def current_document(self, *, market="欧赔"):
        table = """<table class="matchtable"><tr onclick="window.location='/match/change.php?mid=12345&amp;pid=14&amp;Type=odds'">
        <td>威***尔</td><td>initial</td><td>
        <span type="xinsheng">2.50</span><span type="xinping">3.25</span>
        <span type="xinfu">3.00</span></td></tr></table>"""
        url = "https://m.okooo.com/match/odds.php?MatchID=12345"
        return {"market": market, "body": table, "observed_dom": table, "url": url,
                "observation_url": url, "status": 200, "from_cache": False,
                "first_seen_at": "2035-05-01T12:00:00+00:00",
                "raw_sha256": hashlib.sha256(table.encode()).hexdigest(),
                "observed_dom_sha256": hashlib.sha256(table.encode()).hexdigest()}

    def test_current_native_company_values_and_missing_contracts(self):
        decoded = decode_current_quotes(self.current_document(), match_id="12345", market="欧赔")
        row = decoded["rows"][0]
        self.assertEqual(row["bookmaker"], "okooo:14")
        self.assertEqual([row[key] for key in ("home", "draw", "away")], [2.5, 3.25, 3.])
        self.assertIsNone(row["quote_at"])
        self.assertEqual(row["qualification_errors"],
                         ["settlement_rules_unproven", "native_price_format_unproven"])

    def test_current_wrong_fixture_type_url_and_duplicate_company_rejected(self):
        original = self.current_document()
        for field, replacement in (
                ("url", original["url"] + "&MatchID=999"),
                ("observation_url", original["url"].replace("12345", "999")),
                ("observed_dom", original["observed_dom"].replace("Type=odds", "Type=Kelly")),
                ("observed_dom", original["observed_dom"] * 2)):
            document = deepcopy(original)
            document[field] = replacement
            document["observed_dom_sha256"] = hashlib.sha256(document["observed_dom"].encode()).hexdigest()
            with self.subTest(field=field), self.assertRaises(ValueError):
                decode_current_quotes(document, match_id="12345", market="欧赔")

    def test_current_declared_prices_and_verified_do_not_replace_source(self):
        from domain.market_capture import bind_current_quotes
        block = {"current_quote_document": self.current_document(), "companies": [
            {"company": "invented", "final": {"home": 1.01, "verified": True,
                                             "rules": "90min", "raw_format": "decimal"}}]}
        bind_current_quotes(block, match_id="12345", market="欧赔")
        final = block["companies"][0]["final"]
        self.assertEqual(final["home"], 2.5)
        self.assertFalse(final["verified"])
        self.assertNotIn("rules", final)
        self.assertNotIn("raw_format", final)

    def test_failed_native_requalification_clears_previous_executable_aliases(self):
        from domain.market_capture import bind_current_quotes
        for damaged in (False, True):
            document = self.current_document()
            if damaged:
                document["observed_dom"] += "changed"
            block = {"current_quote_document": document,
                     "first_seen": {"verified": True}, "current": {"verified": True},
                     "latest_as_of": {"verified": True}, "execution_company": "old"}
            if damaged:
                with self.assertRaisesRegex(ValueError, "current_document_unverified"):
                    bind_current_quotes(block, match_id="12345", market="欧赔")
            else:
                bind_current_quotes(block, match_id="12345", market="欧赔")
            for key in ("first_seen", "current", "latest_as_of", "execution_company"):
                self.assertNotIn(key, block)

    def test_browser_source_document_uses_main_frame_and_preserves_response_bytes(self):
        from okooo_save_snapshot import LocalChromeSession
        session = LocalChromeSession(0)
        session.eval_json = lambda expression: {"url": "https://m.okooo.com/main"}
        session.document_responses = {
            "main": {"request_id": "main-request", "url": "https://m.okooo.com/main",
                     "status": 200, "from_cache": False},
            "ad-frame": {"request_id": "advert-request", "url": "https://other.invalid/ad",
                         "status": 200, "from_cache": False}}
        calls = []
        def cdp(method, params=None):
            calls.append((method, params))
            if method == "Page.getFrameTree":
                return {"frameTree": {"frame": {"id": "main", "url": "https://m.okooo.com/main"}}}
            return {"body": "<html>\r\n真实原文</html>", "base64Encoded": False}
        session._cdp = cdp
        result = session.source_document()
        self.assertEqual(result["body"], "<html>\r\n真实原文</html>")
        self.assertEqual(calls[-1][1], {"requestId": "main-request"})
        self.assertEqual(result["raw_sha256"], hashlib.sha256(result["body"].encode()).hexdigest())

    def document(self):
        body = """<a class="changeNav selected" pid="14">威**尔</a>
        <table class="changeTable"><tr><td><span>2.30</span><span>3.25</span><span>3.00</span></td>
        <td class="timetd jsChangeContent" time="10-30 20:14">赛前7小时45分</td></tr></table>"""
        return {"body": body, "url": "https://m.okooo.com/match/change.php?mid=1332886&pid=14&Type=Odds",
                "raw_sha256": hashlib.sha256(body.encode()).hexdigest(), "status": 200,
                "from_cache": False, "first_seen_at": "2026-10-30T15:00:00+00:00"}

    def test_history_preserves_native_time_without_manufacturing_year_or_format(self):
        result = decode_quote_history(self.document(), match_id="1332886", market="欧赔")
        self.assertEqual(result["rows"][0]["native_time"], "10-30 20:14")
        self.assertNotIn("quote_at", result["rows"][0])
        self.assertIn("native_price_format_unproven", result["qualification_errors"])

    def test_raw_tampering_wrong_identity_and_aggregate_rejected(self):
        for change in ("body", "id", "aggregate", "cache"):
            document = self.document()
            if change == "body":
                document["body"] += "changed"
            elif change == "id":
                document["url"] = document["url"].replace("1332886", "1332887")
            elif change == "aggregate":
                document["url"] = document["url"].replace("pid=14", "pid=24")
            else:
                document["from_cache"] = True
            with self.subTest(change=change), self.assertRaises(ValueError):
                decode_quote_history(document, match_id="1332886", market="欧赔")

    def test_complete_company_chain_can_be_selected_without_relabelling_consensus(self):
        clock = datetime(2035, 5, 1, 12, tzinfo=timezone.utc)
        market, policy, _ = qualified_fixture(clock)
        original = deepcopy(market)
        for name in ("欧赔", "亚值", "大小球"):
            market[name].update(company_mode="multi_company_consensus", companies=[
                {"company": "average", "initial": {}, "final": {}},
                {"company": "native", "initial": deepcopy(market[name]["initial"]),
                 "final": deepcopy(market[name]["final"])}])
        captured = attach_captured_chain(market, raw_reference={"record_id": "raw"}, captured_at=clock.isoformat())
        self.assertTrue(captured["passed"], captured)
        self.assertTrue(assess_market_chain(market, as_of=clock.isoformat(), policy=policy)["passed"])
        self.assertEqual(market["欧赔"]["consensus_prices"]["final"], original["欧赔"]["final"])
        self.assertEqual(market["欧赔"]["company_mode"], "multi_company_consensus")
        market["欧赔"]["native_quote_document"] = self.document()
        from okooo_live_snapshot import extract_current_odds
        extracted = extract_current_odds(market)
        self.assertEqual(extracted["欧赔"]["native_quote_document"], self.document())
        self.assertEqual(extracted["欧赔"]["consensus_prices"], market["欧赔"]["consensus_prices"])

    def test_unqualified_company_cannot_be_selected_and_line_swap_is_rejected(self):
        clock = datetime(2035, 5, 1, 12, tzinfo=timezone.utc)
        market, policy, _ = qualified_fixture(clock)
        changed = deepcopy(market)
        changed["亚值"]["final"]["line"] += .25
        self.assertIn("亚值.consumed_quote:line_mismatch",
                      assess_market_chain(changed, as_of=clock.isoformat(), policy=policy)["errors"])
        for name in ("欧赔", "亚值", "大小球"):
            market[name].update(company_mode="multi_company_consensus", companies=[
                {"initial": deepcopy(market[name]["initial"]), "final": deepcopy(market[name]["final"])}])
            market[name]["companies"][0]["final"].pop("quote_at")
        self.assertFalse(attach_captured_chain(market, raw_reference={"record_id": "raw"},
                                              captured_at=clock.isoformat())["passed"])


class FirstSeenSnapshotTest(unittest.TestCase):
    def setUp(self):
        self.clock = datetime.now(timezone.utc)
        self.mode = "first_seen_snapshot_v1"
        self.policy = {"qualified": True, "policy_version": "test-snapshot-only",
                       "mode": self.mode, "max_capture_age_seconds": 1800,
                       "max_market_skew_seconds": 300}

    def source(self):
        market, _, _ = qualified_fixture(self.clock)
        market.update(match_id="12345", league_code="test", match_date="2035-05-01",
                      home_team="A", away_team="B")
        for name in ("欧赔", "亚值", "大小球"):
            row = deepcopy(market[name]["final"])
            row.pop("quote_at")
            market[name] = {"company_mode": "single_company",
                            "initial": {}, "final": deepcopy(row),
                            "companies": [{"initial": {}, "final": row}]}
        return market

    def attach(self, market, seconds=0, baseline=None, record_id="raw-current"):
        result = attach_captured_chain(market, raw_reference={"record_id": record_id},
            captured_at=(self.clock + timedelta(seconds=seconds)).isoformat(),
            mode=self.mode, baseline=baseline)
        return result

    def test_first_capture_needs_no_opening_or_source_quote_time(self):
        market = self.source()
        self.assertTrue(self.attach(market)["passed"])
        gate = assess_market_chain(market, as_of=self.clock, policy=self.policy)
        self.assertTrue(gate["passed"], gate)
        self.assertIsNone(market["欧赔"]["current"]["quote_at"])
        self.assertEqual(market["欧赔"]["first_seen"]["source_kind"], "source_first_seen")
        self.assertFalse(assess_market_chain(market, as_of=self.clock, policy={
            "qualified": True, "policy_version": "legacy", "max_quote_age_seconds": 1800,
            "max_market_skew_seconds": 300})["passed"])
        from domain.market_review import build_market_review_snapshot
        review = build_market_review_snapshot({"market_snapshot": market})
        self.assertEqual(review["comparison_status"], "first_observation")
        self.assertIsNone(review["euro"]["odds_delta"]["home"])

    def test_live_comparison_tracks_lines_prices_and_frozen_baseline(self):
        first = self.source()
        self.attach(first, record_id="raw-first")
        current = self.source()
        current["欧赔"]["companies"][0]["final"]["home"] = 2.4
        current["亚值"]["companies"][0]["final"]["line"] = -.25
        current["大小球"]["companies"][0]["final"]["line"] = 2.75
        self.assertTrue(self.attach(current, 60, baseline=first)["passed"])
        from domain.market_review import build_market_review_snapshot
        review = build_market_review_snapshot({"market_snapshot": current})
        self.assertAlmostEqual(review["euro"]["odds_delta"]["home"], -.1)
        self.assertEqual(review["asian"]["line_delta"], -.25)
        self.assertEqual(review["totals"]["line_delta"], .25)
        self.assertFalse(review["totals"]["same_line_price_comparison"])
        self.assertEqual(current["欧赔"]["first_seen"]["source_snapshot_id"], "raw-first")
        self.assertEqual(current["欧赔"]["current"]["source_snapshot_id"], "raw-current")

    def test_cross_fixture_company_rule_and_format_not_comparable(self):
        first = self.source()
        self.attach(first)
        for field, value in (("match_id", "999"), ("bookmaker", "other"),
                             ("rules", "extra_time"), ("raw_format", "hong_kong")):
            current = self.source()
            if field == "match_id":
                current[field] = value
            else:
                current["欧赔"]["companies"][0]["final"][field] = value
            with self.subTest(field=field):
                self.assertFalse(self.attach(current, 60, baseline=first)["passed"])

    def test_source_future_time_and_invalid_prices_block(self):
        for field, value in (("quote_at", (self.clock + timedelta(seconds=10)).isoformat()),
                             ("quote_at", "10-31 11:00"), ("home", float("nan")),
                             ("home", True), ("verified", False), ("rules", None),
                             ("bookmaker", "99家平均")):
            market = self.source()
            market["欧赔"]["companies"][0]["final"][field] = value
            with self.subTest(field=field):
                self.assertFalse(self.attach(market)["passed"])

    def test_missing_market_and_verification_block(self):
        market = self.source()
        market.pop("大小球")
        self.assertFalse(self.attach(market)["passed"])
        market = self.source()
        market["欧赔"]["verification_required"] = True
        self.assertFalse(self.attach(market)["passed"])

    def test_capture_freshness_and_future_baseline(self):
        market = self.source()
        self.attach(market)
        self.assertFalse(assess_market_chain(market,
            as_of=self.clock + timedelta(seconds=1801), policy=self.policy)["passed"])
        older = self.source()
        self.assertFalse(self.attach(older, -1, baseline=market)["passed"])

    def test_hong_kong_projection_retains_same_observation(self):
        market = self.source()
        for name, keys in (("亚值", ("home_water", "away_water")),
                           ("大小球", ("over", "under"))):
            row = market[name]["companies"][0]["final"]
            row.update(raw_format="hong_kong", format="hong_kong")
            for key in keys:
                row[key] -= 1
        self.assertTrue(self.attach(market)["passed"])
        from okooo_live_snapshot import extract_current_odds
        projected = extract_current_odds(market)
        gate = assess_market_chain(projected, as_of=self.clock, policy=self.policy)
        self.assertTrue(gate["passed"], gate)
        projected["亚值"]["initial"]["home_water"] += .1
        self.assertFalse(assess_market_chain(projected, as_of=self.clock, policy=self.policy)["passed"])

    def test_nonfinite_consumed_or_alias_prices_and_unknown_policy_block(self):
        original = self.source()
        self.attach(original)
        for phase in ("initial", "final"):
            for value in (float("nan"), float("inf")):
                changed = deepcopy(original)
                changed["欧赔"][phase]["home"] = value
                with self.subTest(phase=phase, value=value):
                    self.assertFalse(assess_market_chain(changed, as_of=self.clock,
                                                         policy=self.policy)["passed"])
        self.assertFalse(assess_market_chain(original, as_of=self.clock,
                         policy={**self.policy, "mode": "unknown"})["passed"])

    def test_multicompany_refresh_keeps_first_seen_company(self):
        first = self.source()
        first["欧赔"]["companies"][0]["final"]["bookmaker"] = "Z-native"
        self.attach(first)
        current = self.source()
        row = deepcopy(current["欧赔"]["companies"][0]["final"])
        earlier_sorting = {**row, "bookmaker": "A-native"}
        matched = {**row, "bookmaker": "Z-native"}
        current["欧赔"].update(company_mode="multi_company_consensus", companies=[
            {"final": earlier_sorting}, {"final": matched}])
        result = self.attach(current, 60, baseline=first)
        self.assertTrue(result["passed"], result)
        self.assertEqual(current["欧赔"]["execution_company"], "Z-native")

    def test_snapshot_market_skew_uses_observation_time(self):
        market = self.source()
        self.attach(market)
        for phase in ("first_seen", "current", "initial", "latest_as_of"):
            market["大小球"][phase]["captured_at"] = (self.clock - timedelta(seconds=301)).isoformat()
        gate = assess_market_chain(market, as_of=self.clock, policy=self.policy)
        self.assertIn("markets:asynchronous", gate["errors"])

    def test_current_raw_handicap_conflict_survives_snapshot_company_projection(self):
        market = self.source()
        company = market["亚值"]["companies"][0]
        company["_matched_line"] = "1.90 平/半 1.90 1.90 受平/半 1.90"
        company["final"].update(line=-.25, handicap_value=-.25)
        result = self.attach(market)
        self.assertFalse(result["passed"])
        self.assertIn("亚值:current_source_line_conflict", result["errors"])
        market = self.source()
        company = market["亚值"]["companies"][0]
        company["_matched_line"] = "1.90 平/半 1.90 1.90 受平/半 1.90"
        company["initial"] = {"handicap_value": 99}
        company["final"].update(line=.25, handicap_value=.25)
        self.assertTrue(self.attach(market)["passed"])

    def test_immutable_capture_survives_model_block_and_file_overwrite(self):
        from domain.evidence_records import record_market_capture, evidence_eligible
        from storage.revisions import RevisionRepository
        with TemporaryDirectory() as root:
            first = self.source()
            ref = record_market_capture(root, first, raw_uri="same-file.json")
            repository = RevisionRepository(root)
            frozen_first = deepcopy(first)
            raw_first = first["market_chain_capture"]["raw_record_id"]
            second = self.source()
            second["欧赔"]["companies"][0]["final"]["home"] = 2.4
            record_market_capture(root, second, raw_uri="same-file.json")
            baseline_ref = second["market_chain_capture"]["baseline_reference"]
            self.assertEqual(baseline_ref["record_id"], raw_first)
            self.assertEqual(first, frozen_first)
            evidence = repository.get(ref["record_id"])
            self.assertTrue(evidence_eligible(evidence, as_of=datetime.now(timezone.utc)))
            self.assertIsNone(evidence["source_quote_at"])
            self.assertEqual(repository.list_records("model_activation"), [])
            self.assertEqual(repository.list_records("prediction"), [])
            raw = repository.get_record(second["market_chain_capture"]["raw_record_id"])
            reproduced = reconstruct_snapshot_capture(repository, raw, baseline_reference=baseline_ref)
            self.assertEqual(reproduced, second)
            with self.assertRaisesRegex(ValueError, "first_seen_raw_reference_invalid"):
                reconstruct_snapshot_capture(repository, raw, baseline_reference={
                    **baseline_ref, "payload_hash": "tampered"})
            self.assertEqual(first_seen_reference(repository, raw["payload"]["payload"],
                             before=raw["payload"]["first_seen_at"]), baseline_ref)

    def test_partial_capture_saved_but_not_used_as_first_seen(self):
        from domain.evidence_records import record_market_capture
        from storage.revisions import RevisionRepository
        with TemporaryDirectory() as root:
            partial = self.source()
            partial.pop("大小球")
            record_market_capture(root, partial, raw_uri="partial.json")
            full = self.source()
            record_market_capture(root, full, raw_uri="full.json")
            self.assertIsNone(full["market_chain_capture"]["baseline_reference"])
            self.assertEqual(len(RevisionRepository(root).list_records("raw_market_capture")), 2)

    def test_current_document_tampering_rejected(self):
        market = self.source()
        body, dom = "<html>raw</html>", "<html>view</html>"
        market["欧赔"]["current_quote_document"] = {
            "market": "欧赔", "body": body, "observed_dom": dom,
            "status": 200, "from_cache": False, "first_seen_at": self.clock.isoformat(),
            "raw_sha256": hashlib.sha256(body.encode()).hexdigest(),
            "observed_dom_sha256": hashlib.sha256(dom.encode()).hexdigest()}
        changed = deepcopy(market)
        self.assertFalse(self.attach(market)["passed"])
        self.assertIn("欧赔:current_market_identity_invalid",
                      market["market_chain_capture"]["errors"])
        changed["欧赔"]["current_quote_document"]["observed_dom"] += "tampered"
        self.assertFalse(self.attach(changed)["passed"])

    def test_current_capture_does_not_navigate_quote_history(self):
        from okooo_save_snapshot import _capture_current_quote_on_current_page
        from unittest.mock import Mock
        browser = Mock()
        browser.source_document.return_value = {"body": "raw", "status": 200, "from_cache": False}
        browser.eval_json.return_value = {"url": "https://m.okooo.com/match/odds.php",
                                         "html": "<html>current</html>"}
        with patch("okooo_save_snapshot._page_blocked_now", return_value=False):
            result = _capture_current_quote_on_current_page(browser, "欧赔")
        browser.open.assert_not_called()
        self.assertIsNone(result["source_quote_at"])
        self.assertEqual(result["observed_dom"], "<html>current</html>")
