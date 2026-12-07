import os
import sys
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import call, patch

from app import cli
from domain.fourteen_issue_prediction import _enforce_fourteen_real_market_gate
from okooo_fetch_sfc_issue import fetch_sfc_issue
import send_fourteen_issue_card


class ForceRefreshDefaultsTest(unittest.TestCase):
    def test_sfc_warm_home_block_stops_before_issue_navigation(self):
        from unittest.mock import Mock
        from runtime.okooo_access import OkoooAccessBlocked
        session = Mock()
        session.access_request_count = 1
        session.open.side_effect = OkoooAccessBlocked(
            {"reason": "http_403", "details": {"url": "https://m.okooo.com/"}})
        with tempfile.TemporaryDirectory() as tmp, patch(
            "okooo_save_snapshot._ensure_local_chrome", return_value={"port": 43123}
        ), patch("okooo_save_snapshot.LocalChromeSession", return_value=session), patch(
            "okooo_fetch_sfc_issue._load_cached_sfc_issue"
        ) as cache:
            with self.assertRaisesRegex(RuntimeError, "sfc_access_verification_required"):
                fetch_sfc_issue(base_dir=tmp, expected_issue="26160")
            evidence = list((Path(tmp) / ".okooo-scraper/sfc/failures").glob("*.json"))
            payload = json.loads(evidence[0].read_text())
            self.assertEqual(payload["source_access"]["warm_up"]["status"], "blocked")
            self.assertEqual(payload["attempt_count"], 1)
            cache.assert_not_called()
        session.open.assert_called_once_with("https://m.okooo.com/")
        session.eval_json.assert_not_called()
        session.close.assert_called_once()

    def test_sfc_cooldown_stops_before_browser_start_and_cache_fallback(self):
        from runtime.okooo_access import open_okooo_site_breaker
        with tempfile.TemporaryDirectory() as tmp:
            state = open_okooo_site_breaker(tmp, reason="http_403")
            with patch("okooo_save_snapshot._ensure_local_chrome") as chrome, patch(
                "okooo_fetch_sfc_issue._load_cached_sfc_issue"
            ) as cache:
                with self.assertRaisesRegex(RuntimeError, "sfc_access_site_cooldown"):
                    fetch_sfc_issue(base_dir=tmp, expected_issue="26160")
            chrome.assert_not_called()
            cache.assert_not_called()
            evidence = list((Path(tmp) / ".okooo-scraper/sfc/failures").glob("*.json"))
            self.assertEqual(len(evidence), 1)
            payload = json.loads(evidence[0].read_text())
            self.assertEqual(payload["attempt_count"], 0)
            self.assertEqual(payload["source_access"]["access_block"]["expires_at"], state["expires_at"])

    def test_sfc_requested_issue_navigation_and_rollover_rejection(self):
        from unittest.mock import Mock
        rows = [{"slot": i, "match_id": str(1000 + i), "league_name": "英冠",
                 "home_team": f"主{i}", "away_team": f"客{i}",
                 "md": "10-31", "match_time": "04:00"} for i in range(1, 15)]
        for actual in ("26153", "26154"):
            session = Mock()
            session.eval_json.side_effect = lambda script: (
                {"issue": actual, "rows": rows} if "const rows" in script else {"ok": 1})
            with tempfile.TemporaryDirectory() as tmp, patch(
                "okooo_save_snapshot._ensure_local_chrome", return_value={"port": 43123}
            ), patch("okooo_save_snapshot.LocalChromeSession", return_value=session), patch(
                "okooo_fetch_sfc_issue.time.sleep"
            ), self.subTest(actual=actual):
                if actual == "26153":
                    result = fetch_sfc_issue(base_dir=tmp, expected_issue="26153",
                        save_cache=False, allow_fixture_cache_fallback=False)
                    self.assertEqual(result["issue"], "26153")
                    self.assertEqual(result["source_access"]["warm_up"]["status"], "complete")
                else:
                    with self.assertRaisesRegex(RuntimeError, "sfc_issue_identity_mismatch"):
                        fetch_sfc_issue(base_dir=tmp, expected_issue="26153", save_cache=False)
                self.assertEqual(session.open.call_args_list, [
                    call("https://m.okooo.com/"),
                    call("https://m.okooo.com/sfc/?LotteryNo=26153")])
                session.close.assert_called_once()

    def test_sfc_formal_refresh_rejects_empty_table_and_cached_rollover(self):
        from unittest.mock import Mock
        from domain.fourteen_issue_prediction import load_issue_matches
        session = Mock()
        session.eval_json.side_effect = lambda script: (
            {"issue": "", "rows": []} if "const rows" in script else {"ok": 1})
        with tempfile.TemporaryDirectory() as tmp, patch(
            "okooo_save_snapshot._ensure_local_chrome", return_value={"port": 43123}
        ), patch("okooo_save_snapshot.LocalChromeSession", return_value=session), patch(
            "okooo_fetch_sfc_issue.time.sleep"
        ), patch("okooo_fetch_sfc_issue._load_cached_sfc_issue") as cache:
            with self.assertRaisesRegex(RuntimeError, "sfc_live_fixture_table_incomplete"):
                fetch_sfc_issue(base_dir=tmp, expected_issue="26153",
                    save_cache=False, allow_fixture_cache_fallback=False)
            cache.assert_not_called()
        with patch("okooo_fetch_sfc_issue.fetch_sfc_issue", return_value={
            "issue": "26154", "matches": [], "warnings": []}):
            with self.assertRaisesRegex(RuntimeError, "sfc_issue_identity_mismatch"):
                load_issue_matches(base_dir=".", issue="26153", force_refresh=True)

    def test_send_card_defaults_to_force_refresh_odds(self):
        captured = {}

        def fake_delivery(base_dir, webhook, entries, *, metadata):
            captured["webhook"] = webhook
            captured["metadata"] = metadata
            return True

        def fake_analyze_issue_as_json(**kwargs):
            captured["analyze_kwargs"] = kwargs
            return {
                "issue": "26130",
                "success_count": 14,
                "blocked_count": 0,
                "error_count": 0,
                "predictions": [],
            }

        argv = ["send_fourteen_issue_card.py", "--issue", "26130", "--match-date", "2026-09-19"]
        with patch.object(sys, "argv", argv), patch.dict(os.environ, {"FEISHU_WEBHOOK_URL": "https://example.invalid/hook"}), patch(
            "send_fourteen_issue_card.fip.analyze_issue_as_json", side_effect=fake_analyze_issue_as_json
        ), patch("domain.external_delivery.send_aggregate_card", side_effect=fake_delivery) as send:
            self.assertEqual(send_fourteen_issue_card.main(), 0)

        self.assertTrue(captured["analyze_kwargs"]["force_refresh_odds"])
        self.assertEqual(captured["analyze_kwargs"]["issue"], "26130")
        self.assertEqual(captured["webhook"], "https://example.invalid/hook")
        send.assert_called_once()
        self.assertEqual(captured["metadata"]["layout"], "fourteen")

    def test_send_card_no_refresh_odds_is_explicit_debug_mode(self):
        captured = {}

        def fake_analyze_issue_as_json(**kwargs):
            captured["analyze_kwargs"] = kwargs
            return {
                "issue": "26130",
                "success_count": 14,
                "blocked_count": 0,
                "error_count": 0,
                "predictions": [],
            }

        argv = ["send_fourteen_issue_card.py", "--issue", "26130", "--no-refresh-odds"]
        stdout = StringIO()
        with patch.object(sys, "argv", argv), patch.dict(os.environ, {"FEISHU_WEBHOOK_URL": "https://example.invalid/hook"}), patch(
            "send_fourteen_issue_card.fip.analyze_issue_as_json", side_effect=fake_analyze_issue_as_json
        ), patch("domain.external_delivery.send_aggregate_card", return_value=True) as send, redirect_stdout(stdout):
            self.assertEqual(send_fourteen_issue_card.main(), 0)

        self.assertFalse(captured["analyze_kwargs"]["force_refresh_odds"])
        self.assertIn("离线/调试模式", stdout.getvalue())
        self.assertIn("不能标记为最新预测", stdout.getvalue())
        send.assert_called_once()

    def test_predict_fourteen_cli_defaults_to_force_refresh_odds(self):
        captured = {}

        def fake_analyze_issue(**kwargs):
            captured["kwargs"] = kwargs
            return {
                "issue": "26130",
                "match_count": 14,
                "success_count": 14,
                "blocked_count": 0,
                "error_count": 0,
                "output_path": "",
            }

        args = Namespace(
            issue="26130",
            issue_source="sfc",
            issue_notice_url="",
            issue_output="",
            no_refresh_odds=False,
            okooo_driver="local-chrome",
            okooo_headed=False,
            no_write=True,
            json=False,
        )
        with patch("domain.fourteen_issue_prediction.analyze_issue", side_effect=fake_analyze_issue):
            cli.run_openclaw_predict_fourteen_issue(args)

        self.assertTrue(captured["kwargs"]["force_refresh_odds"])

    def test_predict_fourteen_cli_warns_when_cache_mode_is_explicit(self):
        captured = {}

        def fake_analyze_issue(**kwargs):
            captured["kwargs"] = kwargs
            return {
                "issue": "26130",
                "match_count": 14,
                "success_count": 14,
                "blocked_count": 0,
                "error_count": 0,
                "output_path": "",
            }

        args = Namespace(
            issue="26130",
            issue_source="sfc",
            issue_notice_url="",
            issue_output="",
            no_refresh_odds=True,
            okooo_driver="local-chrome",
            okooo_headed=False,
            no_write=True,
            json=False,
        )
        stdout = StringIO()
        with patch("domain.fourteen_issue_prediction.analyze_issue", side_effect=fake_analyze_issue), redirect_stdout(stdout):
            cli.run_openclaw_predict_fourteen_issue(args)

        self.assertFalse(captured["kwargs"]["force_refresh_odds"])
        self.assertIn("仅限调试/离线回归", stdout.getvalue())

    def test_sfc_empty_live_parse_falls_back_to_issue_fixture_cache(self):
        class EmptySession:
            def __init__(self, *args, **kwargs):
                pass

            def open(self, url):
                pass

            def eval_json(self, script):
                if "rows" in script:
                    return {"issue": "", "rows": []}
                return {"ok": 1}

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = Path(tmpdir) / ".okooo-scraper" / "sfc"
            cache_dir.mkdir(parents=True)
            cache_path = cache_dir / "26130.json"
            cached_payload = {
                "issue": "26130",
                "source_url": "https://m.okooo.com/sfc/",
                "match_count": 14,
                "matches": [
                    {
                        "issue": "26130",
                        "slot": idx,
                        "league_name": "英超",
                        "home_team": f"主{idx}",
                        "away_team": f"客{idx}",
                        "match_id": str(1000 + idx),
                        "match_date": "2026-09-19",
                        "match_time": "22:00",
                        "raw_text": "",
                    }
                    for idx in range(1, 15)
                ],
                "warnings": [],
            }
            cache_path.write_text(json.dumps(cached_payload, ensure_ascii=False), encoding="utf-8")

            with patch("okooo_save_snapshot._ensure_local_chrome", return_value={"port": 43123}), patch(
                "okooo_save_snapshot.LocalChromeSession", EmptySession
            ), patch("okooo_fetch_sfc_issue.resolve_chrome_path", return_value="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"):
                result = fetch_sfc_issue(base_dir=tmpdir, expected_issue="26130", save_cache=True)

            self.assertEqual(result["issue"], "26130")
            self.assertEqual(result["match_count"], 14)
            self.assertTrue(result["fixture_cache_fallback"])
            self.assertEqual(result["matches"][0]["match_id"], "1001")
            self.assertIn("复用指定期固定场次/MatchID缓存", " ".join(result["warnings"]))
            self.assertEqual(json.loads(cache_path.read_text(encoding="utf-8"))["match_count"], 14)

    def test_fourteen_issue_blocks_when_any_real_market_is_missing(self):
        result = {
            "prediction": "主胜",
            "confidence": 0.62,
            "final_probabilities": {"home_win": 0.62, "draw": 0.21, "away_win": 0.17},
            "top_scores": [("2-0", 0.12)],
            "market_snapshot": {
                "欧赔": {"final": {"home": 1.8, "draw": 3.5, "away": 4.6}},
                "亚值": {"final": {"handicap": -0.5, "home_water": 0.9, "away_water": 0.96}},
                "大小球": {"final": {}},
            },
        }

        gated = _enforce_fourteen_real_market_gate(result)

        self.assertTrue(gated["prediction_blocked"])
        self.assertEqual(gated["prediction"], "数据不完整")
        self.assertEqual(gated["confidence"], 0.0)
        self.assertEqual(gated["top_scores"], [])
        self.assertIn("大小球", gated["fourteen_market_gate"]["missing_markets"])
        self.assertEqual(gated["blocked_shadow_prediction"]["prediction"], "主胜")


if __name__ == "__main__":
    unittest.main()
