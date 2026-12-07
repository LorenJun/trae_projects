import json
import fcntl
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from domain.fourteen_market_trial import (
    analyze_authorized_issue, _atomic_write, _beijing_time, verify_pages, compare_market_basis,
    verified_delivery_report,
)
from domain.prediction_evidence import BEIJING
from domain.lightweight_prediction import _build_over_under, _pick_top_scores
from domain.fourteen_issue_prediction import _ou_summary


class FourteenMarketTrialTest(unittest.TestCase):
    def alias_fixture(self, root, sfc="国米", header="国际米兰", tid="8"):
        from runtime.paths import get_default_paths
        clock, report = self.delivery_fixture(root)
        item = report["predictions"][0]
        item["home_team"] = sfc
        item["league_name"] = "意甲"
        path = get_default_paths(root).alias_map_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"意甲": {"国际米兰": ["国米"],
            "马德里竞技": ["马竞技", "马竞"], "勒阿弗尔": ["阿弗尔"],
            "斯特拉斯堡": ["斯特堡", "斯特拉斯"]}}, ensure_ascii=False))
        snapshot = json.loads(Path(item["result"]["snapshot_path"]).read_text())
        for market in ("欧赔", "亚值", "大小球"):
            doc = snapshot[market]["current_quote_document"]
            dom = doc["body"].replace('href="/team/f1/">主队', f'href="/team/f{tid}/">{header}')
            doc.update(body=dom, observed_dom=dom, raw_sha256=hashlib.sha256(dom.encode()).hexdigest(),
                       observed_dom_sha256=hashlib.sha256(dom.encode()).hexdigest())
        return item, snapshot

    def record_team_fixture(self, root, tid="8", chinese="国际米兰", status=200, logo=None):
        from domain.source_capture import capture_json_response
        from domain.okooo_native import FORMAT
        class Response:
            url = "https://m.okooo.com/team/f" + tid + "/"
            status_code = status
            content = (f'<div class="name-panel"><div class="panel-left">'
                f'<div class="title">{chinese}</div><div>Team English</div></div>'
                f'<div class="panel-right"><img src="https://imgv1.okoooimg.com/Upload/Team/soccer/'
                f'{logo or tid}.png"></div></div>').encode()

            def raise_for_status(self):
                if self.status_code != 200:
                    raise ValueError("fixture_http_status_invalid")
        document, reference = capture_json_response(Response(), base_dir=root, provider="okooo",
            source_url=Response.url, entity="team:" + tid, document_format=FORMAT)
        return {"source_response": reference, "document": document}

    def test_auto_aliases_bind_four_real_abbreviations_and_read_only_reuses_binding(self):
        for sfc, header, tid in (("国米", "国际米兰", "8"), ("马竞技", "马竞", "25"),
                                 ("阿弗尔", "勒阿弗尔", "483"), ("斯特堡", "斯特拉斯", "479")):
            with self.subTest(sfc=sfc), tempfile.TemporaryDirectory() as root:
                item, snapshot = self.alias_fixture(root, sfc, header, tid)
                self.record_team_fixture(root, tid, header)
                with patch("domain.source_capture.capture_okooo_page", side_effect=AssertionError("network")) as capture:
                    checks = verify_pages(snapshot, item, base_dir=root, allow_alias_capture=True)
                    path = Path(root) / "fourteen_29999_collection.json"
                    original = path.read_bytes()
                    self.record_team_fixture(root, tid, header)
                    self.assertEqual(verify_pages(snapshot, item, base_dir=root), checks)
                    self.assertEqual(verify_pages(snapshot, item, base_dir=root, allow_alias_capture=True), checks)
                    self.assertEqual(path.read_bytes(), original)
                    capture.assert_not_called()
                self.assertEqual(checks["name_bindings"]["home_team"]["team_id"], tid)

    def test_auto_alias_captures_missing_native_source_once(self):
        with tempfile.TemporaryDirectory() as root:
            item, snapshot = self.alias_fixture(root)
            with patch("domain.source_capture.capture_okooo_page",
                       side_effect=lambda base_dir, url: self.record_team_fixture(base_dir)) as capture:
                self.assertTrue(verify_pages(snapshot, item, base_dir=root, allow_alias_capture=True)["passed"])
                capture.assert_called_once_with(root, "https://m.okooo.com/team/f8/")

    def test_auto_alias_rejects_unknown_names_and_cross_market_side_or_id_before_network(self):
        for change in ("unknown", "id", "side", "raw", "duplicate"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as root:
                item, snapshot = self.alias_fixture(root)
                doc = snapshot["大小球"]["current_quote_document"]
                text = doc["body"]
                if change == "unknown":
                    item["home_team"] = "未知简称"
                elif change == "id":
                    text = text.replace("/team/f8/", "/team/f9/")
                elif change == "side":
                    text = text.replace("/team/f8/", "/team/f2/").replace("/team/f2/\">客队", "/team/f8/\">客队")
                elif change == "duplicate":
                    for market in ("欧赔", "亚值", "大小球"):
                        d = snapshot[market]["current_quote_document"]
                        t = d["body"].replace("/team/f2/", "/team/f8/")
                        d.update(body=t, observed_dom=t, raw_sha256=hashlib.sha256(t.encode()).hexdigest(),
                                 observed_dom_sha256=hashlib.sha256(t.encode()).hexdigest())
                    text = snapshot["大小球"]["current_quote_document"]["body"]
                else:
                    doc["raw_sha256"] = "invalid"
                if change != "raw":
                    doc.update(body=text, observed_dom=text, raw_sha256=hashlib.sha256(text.encode()).hexdigest(),
                               observed_dom_sha256=hashlib.sha256(text.encode()).hexdigest())
                with patch("domain.source_capture.capture_okooo_page") as capture:
                    with self.assertRaises(ValueError):
                        verify_pages(snapshot, item, base_dir=root, allow_alias_capture=True)
                    capture.assert_not_called()
                self.assertFalse((Path(root) / "fourteen_29999_collection.json").exists())

    def test_auto_alias_rejects_native_conflict_failed_response_and_tampered_binding(self):
        for change in ("name", "logo", "403", "binding"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as root:
                item, snapshot = self.alias_fixture(root)
                if change in ("logo", "403"):
                    with self.assertRaises(ValueError):
                        self.record_team_fixture(root, logo="9" if change == "logo" else None,
                                                 status=403 if change == "403" else 200)
                else:
                    self.record_team_fixture(root, chinese="马竞" if change == "name" else "国际米兰")
                if change == "binding":
                    verify_pages(snapshot, item, base_dir=root, allow_alias_capture=True)
                    path = Path(root) / "fourteen_29999_collection.json"
                    collection = json.loads(path.read_text())
                    collection["matches"][0]["issue_scoped_name_bindings"]["home_team"]["side"] = "away_team"
                    path.write_text(json.dumps(collection))
                with patch("domain.source_capture.capture_okooo_page") as capture:
                    with self.assertRaises(ValueError):
                        verify_pages(snapshot, item, base_dir=root, allow_alias_capture=True)
                    capture.assert_not_called()

    def test_default_alias_verification_is_read_only(self):
        with tempfile.TemporaryDirectory() as root:
            item, snapshot = self.alias_fixture(root)
            with patch("domain.source_capture.capture_okooo_page") as capture:
                with self.assertRaisesRegex(ValueError, "trial_team_alias_unverified"):
                    verify_pages(snapshot, item, base_dir=root)
                capture.assert_not_called()
            self.assertFalse((Path(root) / "fourteen_29999_collection.json").exists())

    def test_native_display_variants_reuse_existing_binding_without_rewriting_it(self):
        with tempfile.TemporaryDirectory() as root:
            item, snapshot = self.alias_fixture(root, "马竞技", "马竞", "25")
            self.record_team_fixture(root, "25", "马德里竞技")
            original = verify_pages(snapshot, item, base_dir=root, allow_alias_capture=True)
            path = Path(root) / "fourteen_29999_collection.json"
            frozen = path.read_bytes()
            for market, name in (("欧赔", "马德里竞"), ("亚值", "马德里竞技"), ("大小球", "马竞")):
                doc = snapshot[market]["current_quote_document"]
                text = doc["body"].replace('>马竞</a>', '>' + name + '</a>')
                doc.update(body=text, observed_dom=text, raw_sha256=hashlib.sha256(text.encode()).hexdigest(),
                           observed_dom_sha256=hashlib.sha256(text.encode()).hexdigest())
            with patch("domain.source_capture.capture_okooo_page") as capture:
                checks = verify_pages(snapshot, item, base_dir=root)
                capture.assert_not_called()
            self.assertEqual(checks["name_bindings"], original["name_bindings"])
            self.assertEqual(path.read_bytes(), frozen)
            doc = snapshot["欧赔"]["current_quote_document"]
            for invalid in ("马", "马德里竞技青年", "另一队"):
                text = doc["body"].replace('>马德里竞</a>', '>' + invalid + '</a>')
                previous = dict(doc)
                doc.update(body=text, observed_dom=text, raw_sha256=hashlib.sha256(text.encode()).hexdigest(),
                           observed_dom_sha256=hashlib.sha256(text.encode()).hexdigest())
                with self.assertRaisesRegex(ValueError, "native_conflict"):
                    verify_pages(snapshot, item, base_dir=root, allow_alias_capture=True)
                doc.update(previous)

    def test_new_binding_accepts_multiple_verified_native_display_variants(self):
        with tempfile.TemporaryDirectory() as root:
            item, snapshot = self.alias_fixture(root, "马竞技", "马竞", "25")
            self.record_team_fixture(root, "25", "马德里竞技")
            doc = snapshot["亚值"]["current_quote_document"]
            text = doc["body"].replace('>马竞</a>', '>马德里竞</a>')
            doc.update(body=text, observed_dom=text, raw_sha256=hashlib.sha256(text.encode()).hexdigest(),
                       observed_dom_sha256=hashlib.sha256(text.encode()).hexdigest())
            checks = verify_pages(snapshot, item, base_dir=root, allow_alias_capture=True)
            self.assertTrue(checks["passed"])
            self.assertEqual(checks["name_bindings"]["home_team"]["team_id"], "25")

    def delivery_fixture(self, root):
        clock = datetime.now(BEIJING)
        run_id = "fixture_run"
        directory = Path(root) / ".okooo-scraper/snapshots/runtime_only/trial_runs/29999" / run_id
        directory.mkdir(parents=True)
        report = {"issue": "29999", "execution_policy": "user_authorized_issue_market_trial_v1",
                  "production_qualified": False, "state": "complete", "success_count": 14,
                  "match_count": 14, "error_count": 0, "blocked_count": 0,
                  "generated_at": clock.isoformat(), "evidence_dir": str(directory),
                  "run_id": run_id, "predictions": []}
        for slot in range(1, 15):
            match = {**self.fixtures()["matches"][0], "slot": slot, "match_id": str(slot)}
            dom = ('<div class="match-nav-content"><a href="/team/f1/">主队</a>'
                   '<span class="date">2099-11-04 18:00</span><a href="/team/f2/">客队</a></div>'
                   '<script>var matchStatusGlobal="-1";</script>')
            snapshot = {"match_id": str(slot), "captured_at": clock.isoformat()}
            for market, final in (
                ("欧赔", {"home": 2., "draw": 3.3, "away": 3.5}),
                ("亚值", {"home_water": 1.9, "away_water": 1.9, "handicap_value": -.25}),
                ("大小球", {"over": 1.9, "under": 1.9, "line": 2.5}),
            ):
                snapshot[market] = {"found": True, "final": final, "current_quote_document": {
                    "status": 200, "from_cache": False, "body": dom, "observed_dom": dom,
                    "raw_sha256": hashlib.sha256(dom.encode()).hexdigest(),
                    "observed_dom_sha256": hashlib.sha256(dom.encode()).hexdigest(),
                    "observation_url": f"https://m.okooo.com/match/odds.php?MatchID={slot}",
                    "first_seen_at": clock.isoformat()}}
            path = directory / f"{slot}.json"
            path.write_text(json.dumps(snapshot))
            result = {"match_date": match["match_date"], "match_time": match["match_time"],
                      "issue": "29999", "issue_slot": slot, "match_id": str(slot),
                      "league_name": match["league_name"], "home_team": match["home_team"],
                      "away_team": match["away_team"],
                      "production_qualified": False, "timestamp": clock.isoformat(),
                      "market_snapshot": snapshot, "snapshot_path": str(path),
                      "snapshot_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                      "source_page_checks": json.loads(json.dumps(verify_pages(snapshot, match, base_dir=root))),
                      "prediction": "主胜", "confidence": .6,
                      "final_probabilities": {"home_win": .6, "draw": .25, "away_win": .15},
                      "over_under": {"available": True, "line": 2.5, "over": .52, "under": .48,
                                     "probability_semantics": "price_implied_weight"}}
            receipt = directory / f"decision_{slot}.json"
            receipt.write_text(json.dumps(result))
            report["predictions"].append({**match, "mode": "market_trial", "result": result,
                "decision_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest()})
        from storage.revisions import RevisionRepository
        repository = RevisionRepository(root)
        keys = ("issue", "slot", "match_id", "league_name", "home_team", "away_team", "match_date", "match_time")
        fixtures = [{key: item[key] for key in keys} for item in report["predictions"]]
        with patch("storage.revisions.datetime") as ledger_clock:
            ledger_clock.now.return_value = clock
            run = repository.append("fourteen_issue_trial_run", run_id,
                {"run_id": run_id, "issue": report["issue"], "generated_at": report["generated_at"], "matches": fixtures})
            report["trial_run_reference"] = {key: run[key] for key in ("record_id", "payload_hash")}
            for item, fixture in zip(report["predictions"], fixtures):
                record = repository.append("fourteen_issue_trial_decision", f"{run_id}:{item['slot']}",
                    {"run_reference": report["trial_run_reference"], "fixture": fixture, "result": item["result"]})
                item["decision_reference"] = {key: record[key] for key in ("record_id", "payload_hash")}
        return clock, report

    def test_market_pages_accept_display_variants_but_reject_changed_native_links(self):
        with tempfile.TemporaryDirectory() as root:
            _, report = self.delivery_fixture(root)
            match = report["predictions"][0]
            snapshot = json.loads(Path(match["result"]["snapshot_path"]).read_text())
            document = snapshot["欧赔"]["current_quote_document"]

            def replace_document(text):
                document["body"] = document["observed_dom"] = text
                document["raw_sha256"] = document["observed_dom_sha256"] = (
                    hashlib.sha256(text.encode()).hexdigest()
                )

            original = document["body"]
            replace_document(original.replace(">客队</a>", ">客队全名</a>"))
            checks = verify_pages(snapshot, match, base_dir=root)
            self.assertTrue(checks["passed"])
            self.assertEqual(checks["pages"][0]["teams"][1][0], "客队全名")
            self.assertEqual(checks["pages"][1]["teams"][1][0], "客队")

            replace_document(original.replace("/team/f2/", "/team/f3/"))
            with self.assertRaisesRegex(ValueError, "cross_market_team_conflict"):
                verify_pages(snapshot, match, base_dir=root)
            replace_document(original.replace("/team/f2/", "/team/unknown/"))
            with self.assertRaisesRegex(ValueError, "team_links_unverified"):
                verify_pages(snapshot, match, base_dir=root)

    def test_delivery_rechecks_frozen_decisions_and_capture_before_rendering(self):
        from send_fourteen_issue_card import build_issue_card
        with tempfile.TemporaryDirectory() as root:
            clock, report = self.delivery_fixture(root)
            self.assertEqual(verified_delivery_report(report, base_dir=root, now=clock), report)
            card = json.dumps(build_issue_card(report, "2099-11-04", base_dir=root), ensure_ascii=False)
            self.assertIn("60.0% / 25.0% / 15.0%", card)
            self.assertIn("盘口权重52%", card)
            self.assertIn("未完成生产验收", card)
            report["predictions"][0]["result"]["confidence"] = .99
            with self.assertRaisesRegex(ValueError, "independent_freeze_changed"):
                verified_delivery_report(report, base_dir=root, now=clock)

    def test_automatic_issue_delivery_reuses_frozen_report_and_records_uncertain_send(self):
        from domain.external_delivery import deliver_prediction_completion

        module = "domain.external_delivery"
        with tempfile.TemporaryDirectory() as root:
            _, report = self.delivery_fixture(root)
            with patch(module + ".configured_webhook", return_value="https://fixture.invalid"), \
                    patch(module + "._post_webhook", side_effect=TimeoutError) as post:
                first = deliver_prediction_completion(root, report, issue=True)
                second = deliver_prediction_completion(root, report, issue=True)
            self.assertEqual(first["status"], "UNKNOWN")
            self.assertEqual(second["status"], "UNKNOWN")
            self.assertEqual(json.loads(Path(first["receipt_path"]).read_text())["run_id"], report["run_id"])
            post.assert_called_once()

    def test_delivery_rejects_partial_resume_expired_and_altered_snapshot(self):
        with tempfile.TemporaryDirectory() as root:
            clock, report = self.delivery_fixture(root)
            for override in ({"state": "partial"}, {"resume_requested": True}, {"success_count": 13}):
                with self.subTest(override=override), self.assertRaisesRegex(ValueError, "complete_fresh"):
                    verified_delivery_report({**report, **override}, base_dir=root, now=clock)
            with self.assertRaisesRegex(ValueError, "refresh_expired"):
                verified_delivery_report(report, base_dir=root, now=clock + timedelta(hours=2))
            Path(report["predictions"][0]["result"]["snapshot_path"]).write_text("{}")
            with self.assertRaisesRegex(ValueError, "frozen_decision_changed"):
                verified_delivery_report(report, base_dir=root, now=clock)

    def test_delivery_accepts_producer_tuples_and_rejects_coordinated_rewrite(self):
        from storage.revisions import digest
        with tempfile.TemporaryDirectory() as root:
            clock, report = self.delivery_fixture(root)
            item = report["predictions"][0]
            result = item["result"]
            snapshot = json.loads(Path(result["snapshot_path"]).read_text())
            result["source_page_checks"] = verify_pages(snapshot, item, base_dir=root)
            self.assertIsInstance(result["source_page_checks"]["pages"][0]["teams"][0], tuple)
            self.assertEqual(digest(verified_delivery_report(report, base_dir=root, now=clock)), digest(report))
            result["confidence"] = .99
            receipt = Path(report["evidence_dir"]) / "decision_1.json"
            receipt.write_text(json.dumps(result))
            item["decision_sha256"] = hashlib.sha256(receipt.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, "independent_freeze_changed"):
                verified_delivery_report(report, base_dir=root, now=clock)

    def test_delivery_rejects_duplicate_fixture_and_stale_page(self):
        with tempfile.TemporaryDirectory() as root:
            clock, report = self.delivery_fixture(root)
            report["predictions"][1]["match_id"] = report["predictions"][0]["match_id"]
            with self.assertRaisesRegex(ValueError, "slot_conflict"):
                verified_delivery_report(report, base_dir=root, now=clock)
        with tempfile.TemporaryDirectory() as root:
            clock, report = self.delivery_fixture(root)
            # Reject freshly generated wrapper timestamps over older pages.
            report["generated_at"] = (clock + timedelta(seconds=2)).isoformat()
            from storage.revisions import RevisionRepository
            repository = RevisionRepository(root)
            record = repository.get_record(report["trial_run_reference"]["record_id"])
            payload = record["payload"]
            payload["generated_at"] = report["generated_at"]
            new = repository.append("fourteen_issue_trial_run", report["run_id"], payload)
            report["trial_run_reference"] = {key: new[key] for key in ("record_id", "payload_hash")}
            with self.assertRaises(ValueError):
                verified_delivery_report(report, base_dir=root, now=clock + timedelta(seconds=3))

    def test_last_delivery_check_rejects_render_that_crosses_kickoff(self):
        from domain.fourteen_market_trial import check_delivery_deadlines
        with tempfile.TemporaryDirectory() as root:
            _, report = self.delivery_fixture(root)
            kickoff = _beijing_time("2099-11-04T18:00:00")
            report["generated_at"] = (kickoff - timedelta(minutes=59)).isoformat()
            check_delivery_deadlines(report, now=kickoff - timedelta(seconds=31))
            for clock in (kickoff - timedelta(seconds=30), kickoff):
                with self.assertRaisesRegex(ValueError, "deadline_reached"):
                    check_delivery_deadlines(report, now=clock)

    def test_final_deadline_rechecks_one_hour_generation_expiry(self):
        from domain.fourteen_market_trial import check_delivery_deadlines
        with tempfile.TemporaryDirectory() as root:
            clock, report = self.delivery_fixture(root)
            check_delivery_deadlines(report, now=clock + timedelta(hours=1))
            with self.assertRaisesRegex(ValueError, "refresh_expired"):
                check_delivery_deadlines(report, now=clock + timedelta(hours=1, microseconds=1))

    def test_yearless_page_date_uses_same_rollover_as_sfc(self):
        with tempfile.TemporaryDirectory() as root:
            _, report = self.delivery_fixture(root)
            item = report["predictions"][0]
            item.update(match_date="2027-01-01", match_time="20:00")
            snapshot = item["result"]["market_snapshot"]
            for market in ("欧赔", "亚值", "大小球"):
                document = snapshot[market]["current_quote_document"]
                dom = document["body"].replace("2099-11-04 18:00", "01-01 20:00")
                document.update(body=dom, observed_dom=dom, first_seen_at="2026-12-31T10:00:00+08:00",
                    raw_sha256=hashlib.sha256(dom.encode()).hexdigest(),
                    observed_dom_sha256=hashlib.sha256(dom.encode()).hexdigest())
            with patch("domain.fourteen_market_trial.datetime") as clock:
                clock.now.return_value = datetime.fromisoformat("2026-12-31T11:00:00+08:00")
                clock.fromisoformat.side_effect = datetime.fromisoformat
                clock.combine.side_effect = datetime.combine
                clock.min = datetime.min
                self.assertTrue(verify_pages(snapshot, item, base_dir=root)["passed"])
                item["match_date"] = "2026-01-01"
                with self.assertRaisesRegex(ValueError, "time_or_status_conflict"):
                    verify_pages(snapshot, item, base_dir=root)

    def test_yearless_next_year_leap_day_requires_a_valid_final_year(self):
        from okooo_fetch_sfc_issue import _resolve_full_date
        self.assertEqual(_resolve_full_date("02-29", datetime(2027, 12, 31)), "2028-02-29")
        self.assertEqual(_resolve_full_date("02-29", datetime(2026, 12, 31)), "")
        self.assertEqual(_resolve_full_date("02-30", datetime(2027, 12, 31)), "")

    def fixtures(self):
        return {"issue": "29999", "notice_url": "https://m.okooo.com/sfc/",
                "matches": [{"issue": "29999", "slot": 1, "match_id": "123",
                             "league_name": "英冠", "home_team": "主队", "away_team": "客队",
                             "match_date": "2099-11-04", "match_time": "18:00"}]}

    def test_default_refresh_does_not_reuse_previous_result(self):
        payload = self.fixtures()
        previous = {"issue": "29999", "execution_policy": "user_authorized_issue_market_trial_v1",
                    "predictions": [{**payload["matches"][0], "mode": "market_trial",
                                     "result": {"source_page_checks": {"passed": True}}}]}
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "prediction.md"
            output.with_suffix(".json").write_text(json.dumps(previous))
            with patch("domain.fourteen_issue_prediction.load_issue_matches", return_value=payload), patch(
                "domain.fourteen_market_trial.run_owned",
                return_value=subprocess.CompletedProcess([], 1, "", "fetch unavailable"),
            ) as run:
                report = analyze_authorized_issue(base_dir=tmp, issue="29999",
                                                  output_path=str(output), write_output=False)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(report["success_count"], 0)

    def test_failed_collection_is_not_complete(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "domain.fourteen_issue_prediction.load_issue_matches", return_value=self.fixtures()
        ), patch("domain.fourteen_market_trial.run_owned",
                 return_value=subprocess.CompletedProcess([], 1, "", "fetch unavailable")):
            report = analyze_authorized_issue(base_dir=tmp, issue="29999", write_output=False)
        self.assertEqual(report["error_count"], 1)
        self.assertEqual(report["state"], "failed")

    def test_score_templates_do_not_claim_event_probabilities(self):
        scores = _pick_top_scores(probabilities={"home_win": .6, "draw": .25, "away_win": .15},
                                  prediction="主胜", handicap_value=-.5, home_water=1.9,
                                  away_water=1.9, ou_line=2.5, over_prob=.52, under_prob=.48)
        self.assertEqual(len(scores), 3)
        self.assertTrue(all(item[1] is None for item in scores))

    def test_asian_totals_prices_are_labelled_market_weights(self):
        for line in (2.0, 2.25, 2.5, 2.75, 3.0):
            with self.subTest(line=line):
                ou = _build_over_under({"大小球": {"final": {"line": line, "over": 1.9, "under": 2.0}}})
                self.assertAlmostEqual(ou["over"] + ou["under"], 1.0)
                self.assertEqual(ou.get("probability_semantics"), "price_implied_weight")
                self.assertIn("盘口权重", _ou_summary({"over_under": ou}))

    def test_output_preserves_previous_reports_and_unique_capture_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "prediction.md"
            output.write_text("previous report")
            old_json = '{"previous": true}'
            output.with_suffix(".json").write_text(old_json)
            with patch("domain.fourteen_issue_prediction.load_issue_matches", return_value=self.fixtures()), patch(
                "domain.fourteen_market_trial.run_owned",
                return_value=subprocess.CompletedProcess([], 1, "", "fetch unavailable")
            ) as run:
                first = analyze_authorized_issue(base_dir=tmp, issue="29999", output_path=str(output))
                second = analyze_authorized_issue(base_dir=tmp, issue="29999", output_path=str(output))
            self.assertNotEqual(first["evidence_dir"], second["evidence_dir"])
            saved = Path(first["evidence_dir"])
            self.assertEqual((saved / "previous_prediction.md").read_text(), "previous report")
            self.assertEqual((saved / "previous_prediction.json").read_text(), old_json)
            self.assertEqual(json.loads(output.with_suffix(".json").read_text())["run_id"], second["run_id"])
            commands = [call.args[0] for call in run.call_args_list]
            self.assertEqual(commands[0][commands[0].index("--out-dir") + 1], first["evidence_dir"])
            self.assertEqual(first["blocked_count"], 1)
            self.assertEqual(first["pending_slots"], [])

    def test_atomic_write_failure_keeps_complete_previous_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            path.write_text('{"old": true}')
            with patch("domain.fourteen_market_trial.os.replace", side_effect=OSError("disk unavailable")):
                with self.assertRaises(OSError):
                    _atomic_write(path, '{"new": true}')
            self.assertEqual(json.loads(path.read_text()), {"old": True})
            self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_concurrent_writer_is_rejected_before_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "prediction.md"
            with output.with_suffix(".lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with patch("domain.fourteen_issue_prediction.load_issue_matches") as load:
                    with self.assertRaisesRegex(ValueError, "trial_output_in_use"):
                        analyze_authorized_issue(base_dir=tmp, issue="29999", output_path=str(output))
                    load.assert_not_called()

    def test_explicit_resume_requires_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "domain.fourteen_issue_prediction.load_issue_matches", return_value=self.fixtures()
        ):
            with self.assertRaisesRegex(ValueError, "trial_resume_checkpoint_missing"):
                analyze_authorized_issue(base_dir=tmp, issue="29999", write_output=False, resume=True)

    def test_resume_rechecks_missing_evidence_and_collects_again(self):
        payload = self.fixtures()
        previous = {"issue": "29999", "execution_policy": "user_authorized_issue_market_trial_v1",
                    "predictions": [{**payload["matches"][0], "mode": "market_trial",
                                     "result": {"source_page_checks": {"passed": True},
                                                "snapshot_path": "/missing/frozen_snapshot.json"}}]}
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "prediction.md"
            output.with_suffix(".json").write_text(json.dumps(previous))
            with patch("domain.fourteen_issue_prediction.load_issue_matches", return_value=payload), patch(
                "domain.fourteen_market_trial.run_owned",
                return_value=subprocess.CompletedProcess([], 1, "", "fetch unavailable")
            ) as run:
                report = analyze_authorized_issue(base_dir=tmp, issue="29999",
                                                  output_path=str(output), write_output=False, resume=True)
            run.assert_called_once()
            self.assertEqual(report["success_count"], 0)
            self.assertIn("恢复证据失效", report["warnings"][-1])

    def test_access_block_lists_unexecuted_slots(self):
        payload = self.fixtures()
        payload["matches"].append({**payload["matches"][0], "slot": 2, "match_id": "456"})
        from runtime.okooo_access import open_okooo_site_breaker
        with tempfile.TemporaryDirectory() as tmp, patch(
            "domain.fourteen_issue_prediction.load_issue_matches", return_value=payload
        ):
            def denied(*args, **kwargs):
                open_okooo_site_breaker(tmp, reason="access_verification_required")
                return subprocess.CompletedProcess([], 1, "", "collector exited")

            with patch("domain.fourteen_market_trial.run_owned", side_effect=denied) as run:
                report = analyze_authorized_issue(base_dir=tmp, issue="29999", write_output=False)
        run.assert_called_once()
        self.assertEqual(report["state"], "access_verification_required")
        self.assertEqual(report["pending_slots"], [2])
        self.assertEqual(report["blocked_count"], 1)

    def test_timeout_and_local_error_do_not_stop_remaining_slots(self):
        payload = self.fixtures()
        payload["matches"] += [{**payload["matches"][0], "slot": slot, "match_id": str(slot)}
                               for slot in (2, 3, 4)]
        timeout = subprocess.TimeoutExpired([], 75)
        timeout.owned_cleanup = {"status": "complete", "parent_reaped": True}
        with tempfile.TemporaryDirectory() as tmp, patch(
            "domain.fourteen_issue_prediction.load_issue_matches", return_value=payload
        ):
            output = Path(tmp) / "prediction.md"
            def local_breaker(cmd, **kwargs):
                snapshot = Path(cmd[cmd.index("--out-dir") + 1]) / "local.json"
                snapshot.write_text(json.dumps({"欧赔": {"blocked": True, "verification_required": True,
                                                        "breaker_scope": "match_market"}}))
                return subprocess.CompletedProcess([], 0, str(snapshot), "")

            replies = iter([subprocess.CompletedProcess([], 1, "", "team identity: HTTP 403"),
                            local_breaker, timeout, subprocess.CompletedProcess([], 0, "", "")])
            def collect(*args, **kwargs):
                reply = next(replies)
                if isinstance(reply, Exception):
                    raise reply
                return reply(*args, **kwargs) if callable(reply) else reply

            with patch("domain.fourteen_market_trial.run_owned", side_effect=collect) as run:
                report = analyze_authorized_issue(base_dir=tmp, issue="29999", output_path=str(output))
            saved = json.loads(output.with_suffix(".json").read_text())
        self.assertEqual(run.call_count, 4)
        self.assertEqual(report["state"], "failed")
        self.assertEqual(saved["pending_slots"], [])
        self.assertEqual(saved["predictions"][1]["error"], "trial_match_market_blocked")
        self.assertEqual(saved["predictions"][2]["error"], "trial_fetch_timeout")
        self.assertEqual(saved["predictions"][2]["capture_access"]["owned_cleanup"], timeout.owned_cleanup)
        self.assertEqual(saved["predictions"][3]["error"], "trial_fetch_snapshot_missing")

    def test_native_quote_challenge_stops_later_slots_and_capture_budget_respects_kickoff(self):
        payload = self.fixtures()
        first = payload["matches"][0]
        kickoff = datetime.now(BEIJING) + timedelta(minutes=2)
        first.update(match_date=kickoff.strftime("%Y-%m-%d"), match_time=kickoff.strftime("%H:%M"))
        payload["matches"].append({**first, "slot": 2, "match_id": "456"})
        with tempfile.TemporaryDirectory() as tmp, patch(
            "domain.fourteen_issue_prediction.load_issue_matches", return_value=payload
        ):
            def challenge(cmd, *, timeout, **kwargs):
                self.assertGreater(timeout, 0)
                self.assertLessEqual(timeout, 120)
                snapshot = Path(cmd[cmd.index("--out-dir") + 1]) / "challenge.json"
                snapshot.write_text(json.dumps({"欧赔": {"current_quote_document": {
                    "verification_required": True}}}))
                return subprocess.CompletedProcess([], 0, str(snapshot), "")

            with patch("domain.fourteen_market_trial.run_owned", side_effect=challenge) as run:
                report = analyze_authorized_issue(base_dir=tmp, issue="29999",
                                                  output_path=str(Path(tmp) / "prediction.md"))
        run.assert_called_once()
        self.assertEqual(report["state"], "access_verification_required")
        self.assertEqual(report["pending_slots"], [2])

    def test_aware_capture_time_is_converted_instead_of_relabelled(self):
        self.assertEqual(_beijing_time("2026-11-04T09:00:00+00:00").hour, 17)
        self.assertEqual(_beijing_time("2026-11-04T17:00:00").hour, 17)

    def test_comparison_exposes_company_set_change_without_guessing_aliases(self):
        prior = {"亚值": {"companies": [{"company": "okooo:27"}, {"company": "okooo:84"}]}}
        current = {"亚值": {"companies": [{"company": "Bet365"}, {"company": "澳门彩票"}]}}
        comparison = compare_market_basis(prior, current)
        self.assertEqual(comparison["changed_markets"], ["亚值"])
        self.assertEqual(comparison["markets"]["欧赔"]["status"], "unverified_company_set")
        self.assertIn("不能全部归因", comparison["notice"])

    def test_comparison_ignores_row_order_but_retains_missing_identity_status(self):
        prior = {"欧赔": {"companies": [{"company": "okooo:27"}, {"company": "okooo:84"}]}}
        current = {"欧赔": {"companies": [{"company": "okooo:84"}, {"company": "okooo:27"}]}}
        comparison = compare_market_basis(prior, current)
        self.assertEqual(comparison["markets"]["欧赔"]["status"], "same_recorded_company_set")
        self.assertEqual(comparison["changed_markets"], [])
        self.assertEqual(comparison["markets"]["大小球"]["status"], "unverified_company_set")

    def test_resume_preserves_verified_result_after_json_round_trip(self):
        payload = self.fixtures()
        match = payload["matches"][0]
        match["match_date"] = "2020-11-04"
        dom = ('<div class="match-nav-content"><a href="/team/f1/">主队</a>'
               '<span class="date">2020-11-04 18:00</span><a href="/team/f2/">客队</a></div>'
               '<script>var matchStatusGlobal="-1";</script>')
        snapshot = {"match_id": "123", "captured_at": "2020-11-04T17:00:00+08:00"}
        for market, final in (
            ("欧赔", {"home": 2.0, "draw": 3.3, "away": 3.5}),
            ("亚值", {"home_water": 1.9, "away_water": 1.9, "handicap_value": -.25}),
            ("大小球", {"over": 1.9, "under": 1.9, "line": 2.5}),
        ):
            snapshot[market] = {"found": True, "final": final, "current_quote_document": {
                "status": 200, "from_cache": False, "body": dom, "observed_dom": dom,
                "raw_sha256": hashlib.sha256(dom.encode()).hexdigest(),
                "observed_dom_sha256": hashlib.sha256(dom.encode()).hexdigest(),
                "observation_url": "https://www.okooo.com/soccer/odds/?MatchID=123",
                "first_seen_at": snapshot["captured_at"],
            }}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.json"
            path.write_text(json.dumps(snapshot))
            result = {"source_page_checks": verify_pages(snapshot, match, base_dir=tmp),
                      "snapshot_path": str(path),
                      "snapshot_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                      "top_scores": [["1-0", .2]],
                      "over_under": {"available": True, "over": .52, "under": .48, "line": 2.5},
                      "persistence_time_gate": {"passed": True}}
            previous = {"issue": "29999", "execution_policy": "user_authorized_issue_market_trial_v1",
                        "predictions": [{**match, "mode": "market_trial", "result": result}]}
            output = Path(tmp) / "prediction.md"
            output.with_suffix(".json").write_text(json.dumps(previous))
            with patch("domain.fourteen_issue_prediction.load_issue_matches", return_value=payload), patch(
                "domain.fourteen_market_trial.run_owned"
            ) as run:
                report = analyze_authorized_issue(base_dir=tmp, issue="29999",
                                                  output_path=str(output), write_output=False, resume=True)
            run.assert_not_called()
            self.assertEqual(report["success_count"], 1)
            self.assertEqual(report["state"], "complete")
            restored = report["predictions"][0]["result"]
            self.assertEqual(restored["top_scores"], [["1-0", None]])
            self.assertEqual(restored["over_under"]["probability_semantics"], "price_implied_weight")
            result["score_probability_semantics"] = "market_implied_unconditional_v1"
            result["score_projection"] = {"global_top3": [["1-0", .2]]}
            result["score_protection"] = {"平局": ["1-1", .15]}
            output.with_suffix(".json").write_text(json.dumps(previous))
            with patch("domain.fourteen_issue_prediction.load_issue_matches", return_value=payload), patch(
                "domain.fourteen_market_trial.run_owned"
            ) as run:
                refreshed = analyze_authorized_issue(base_dir=tmp, issue="29999",
                                                    output_path=str(output), write_output=False, resume=True)
            run.assert_not_called()
            new = refreshed["predictions"][0]["result"]
            self.assertEqual(new["top_scores"], [["1-0", .2]])
            self.assertEqual(new["score_projection"], result["score_projection"])
            self.assertEqual(new["score_protection"], result["score_protection"])
