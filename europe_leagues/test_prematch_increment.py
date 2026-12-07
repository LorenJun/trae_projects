"""Synthetic isolated execution checks; never production training or hit-rate evidence."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import gzip
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from domain import prematch_increment as inc
from domain.selection_decision import seal, verified
from domain.selection_policy import build_selection_policy
from storage.revisions import RevisionRepository, digest
from test_market_process import fixture as market_fixture
from test_prematch_context import bundle as schedule_fixture


def inputs():
    now = datetime.now(timezone.utc)
    kickoff = now+timedelta(hours=2)
    snapshot = market_fixture((now-timedelta(minutes=1)).isoformat())
    snapshot.update(kickoff=kickoff.isoformat(),
                    match_date=kickoff.astimezone(inc.BEIJING).date().isoformat(),
                    match_time=kickoff.astimezone(inc.BEIJING).strftime("%H:%M"))
    projection = {"league_code": "serie_a", "home_team": "Home", "away_team": "Away",
        "match_id": "123", "market_snapshot": snapshot,
        "final_probabilities": {"home_win": .62, "draw": .23, "away_win": .15},
        "candidate_trial_refs": {"authorization": {"record_id": "route", "payload_hash": "hash"},
                                 "direction": {"record_id": "d", "payload_hash": "dh"}},
        "production_qualified": False, "candidate_delivery_status": "complete"}
    projection["selection_policy"] = build_selection_policy(projection)
    seal(projection, scope="candidate_observation")
    target = {"id": "fotmob:456", "league": "serie_a", "season": "2026",
              "kickoff": kickoff.isoformat(), "date": snapshot["match_date"],
              "home_id": "10", "away_id": "20"}
    direction = {"calculated": {"target": target},
                 "inputs": {"snapshot": snapshot, "as_of": now.isoformat(), "route": {"id": "model"}}}
    return projection, direction


def learning_rows():
    current = {"policy_version": "p", "baseline_version": "b", "window": "T60",
               "target": {"id": "target", "league": "serie_a", "date": "2099-12-01"},
               "baseline": {"home_win": .6, "draw": .25, "away_win": .15},
               "features": {"groups": {}, "top": 0, "alternatives": [1, 2]}}
    for name in inc.MODULES:
        current["features"]["groups"][name] = {"available": True, "values": [2., 1.]}
    rows = []
    for i in range(66):
        body = deepcopy(current)
        body["target"] = {"id": str(i), "league": "serie_a", "date": f"2099-11-{1+i//3:02d}"}
        body["frozen_at"] = f"2099-11-{1+i//3:02d}T20:00:00+08:00"
        body["label"] = i % 3
        for name in inc.MODULES:
            body["features"]["groups"][name]["values"] = [float(i % 3), float((i % 3)-1)]
        rows.append({"payload": body})
    return current, rows


class PrematchIncrementTest(unittest.TestCase):
    def test_review_refresh_clock_respects_explicit_cutoff(self):
        before = datetime(2026, 11, 8, 12, tzinfo=timezone.utc)
        after = before+timedelta(hours=3)
        with TemporaryDirectory() as root:
            for cutoff, expected, calls in ((None, after.isoformat(), 2),
                                            (before.isoformat(), before.isoformat(), 0)):
                with self.subTest(cutoff=cutoff), patch.object(inc, "datetime") as clock, \
                        patch("domain.prematch_information.capture_results") as capture:
                    clock.now.side_effect = [before, after]
                    result = inc.review(root, refresh_results=True, as_of=cutoff)
                capture.assert_called_once_with(root, [])
                self.assertEqual(result["evaluated_at"], expected)
                self.assertEqual(clock.now.call_count, calls)
                self.assertEqual(result["failures"], [])

    def test_prediction_checkpoint_recovers_after_companion_timeout_and_revalidates(self):
        from domain.predictor import DomainPredictor
        from runtime.code_version import GUARD
        recovered_result = {"recovered": True}
        with TemporaryDirectory() as root, patch.dict("os.environ", {"PREDICT_CHECKPOINT_ID": "same-task"}), \
                patch("domain.predictor.EnhancedPredictor", autospec=True) as factory, \
                patch("domain.prematch_information.prepare", side_effect=[
                    TimeoutError("companion timeout"), recovered_result]) as prepare, \
                patch("domain.publication.delivery_prediction",
                      return_value={"candidate_delivery_status": "complete"}) as verify:
            factory.return_value.base_dir = root
            raw = {"candidate_execution_status": "complete", "candidate_receipt": {"id": "x"},
                   "current_odds": {"captured_at": datetime.now(timezone.utc).isoformat()}}
            factory.return_value.predict_match.return_value = raw
            predictor = DomainPredictor()
            with self.assertRaises(TimeoutError):
                predictor.predict_match(home_team="A", away_team="B", league_code="serie_a")
            self.assertEqual(predictor.predict_match(home_team="A", away_team="B",
                                                    league_code="serie_a"), recovered_result)
            factory.return_value.predict_match.assert_called_once()
            verify.assert_called_once_with(raw, base_dir=root)
            self.assertEqual(prepare.call_count, 2)
            saved = RevisionRepository(root).history("completed_prediction_checkpoint", "same-task")[-1]["payload"]
            self.assertEqual(saved["source_hash"], GUARD.sha256)

    def test_checkpoint_requires_matching_request_and_current_public_verification(self):
        from domain.predictor import DomainPredictor
        with TemporaryDirectory() as root, patch.dict("os.environ", {"PREDICT_CHECKPOINT_ID": "same-task"}), \
                patch("domain.predictor.EnhancedPredictor", autospec=True) as factory, \
                patch("domain.prematch_information.prepare", side_effect=lambda root, result: result), \
                patch("domain.publication.delivery_prediction",
                      return_value={"candidate_delivery_status": "blocked"}) as verify:
            factory.return_value.base_dir = root
            raw = {"candidate_execution_status": "complete",
                   "current_odds": {"captured_at": datetime.now(timezone.utc).isoformat()}}
            factory.return_value.predict_match.return_value = raw
            predictor = DomainPredictor()
            predictor.predict_match(home_team="A", away_team="B", league_code="serie_a")
            predictor.predict_match(home_team="Other", away_team="B", league_code="serie_a")
            verify.assert_not_called()
            predictor.predict_match(home_team="Other", away_team="B", league_code="serie_a")
            verify.assert_called_once()
            self.assertEqual(factory.return_value.predict_match.call_count, 3)

    def test_companion_capture_exhaustion_never_starts_network_or_suspends_source(self):
        from collectors.fotmob_prematch import Capture
        from collectors.jingcai_sales import capture_sales
        import time
        with TemporaryDirectory() as root:
            capture = Capture(Path(root) / "captured")
            self.addCleanup(capture.session.close)
            capture.deadline = time.monotonic() - 1
            with patch.object(capture.session, "get") as get, self.assertRaisesRegex(ValueError, "budget_exhausted"):
                capture.fetch("https://www.fotmob.com/match/123")
            get.assert_not_called()
            with patch("collectors.jingcai_sales.requests.Session") as session:
                result = capture_sales(root, {}, capture)
            session.assert_not_called()
            self.assertFalse(result["verified"])
            self.assertEqual(RevisionRepository(root).history("jingcai_sales_source_failure", "sporttery"), [])

    def test_windows_are_actual_inference_windows(self):
        clock = "2099-11-07T20:00:00+08:00"
        for minute, expected in ((120, "early"), (60, "T60"), (50, "T60"), (30, "T30"),
                                 (20, "T30"), (15, "T10"), (5, "T10"), (1, "other_prematch")):
            kickoff = (inc.parse_time(clock)+timedelta(minutes=minute)).isoformat()
            self.assertEqual(inc.window(kickoff, clock), expected)

    def test_no_evidence_is_not_zero_or_model_consumed(self):
        p, d = inputs()
        target = dict(d["calculated"]["target"], baseline=p["final_probabilities"])
        with TemporaryDirectory() as root:
            process = inc.observe_process(RevisionRepository(root),
                dict(target, market_snapshot=p["market_snapshot"]), as_of=d["inputs"]["as_of"])
            features = inc.feature_bundle(p["market_snapshot"], target, {}, process)
        self.assertTrue(all(not g["available"] and g["values"] is None for g in features["groups"].values()))

    def test_training_excludes_target_same_day_future_league_version_window_and_duplicates(self):
        current, rows = learning_rows()
        expected = inc.train(rows, current, "cross_competition_load")
        self.assertTrue(expected["trained"])
        damaged = []
        for change in ("same_day", "future", "league", "version", "window", "target"):
            body = deepcopy(rows[0]["payload"])
            if change == "same_day":
                body["target"]["date"] = current["target"]["date"]
            elif change == "future":
                body["target"]["date"] = "2100-01-01"
            elif change == "league":
                body["target"]["league"] = "la_liga"
            elif change == "version":
                body["baseline_version"] = "other"
            elif change == "window":
                body["window"] = "T30"
            else:
                body["target"]["id"] = current["target"]["id"]
            damaged.append({"payload": body})
        actual = inc.train(rows+damaged+[deepcopy(rows[0])], current, "cross_competition_load")
        self.assertEqual(actual, expected)
        self.assertEqual(len(actual["training_ids"]), 66)

    def test_all_modules_really_fit_and_project_with_probability_cap(self):
        current, rows = learning_rows()
        changed = 0
        for name in inc.MODULES:
            model = inc.train(rows, current, name)
            self.assertTrue(model["trained"], name)
            probabilities = inc.candidate_probabilities(current, name, model)
            self.assertAlmostEqual(sum(probabilities.values()), 1.)
            self.assertTrue(all(v > 0 for v in probabilities.values()))
            self.assertLessEqual(max(abs(probabilities[k]-current["baseline"][k])
                                      for k in inc.OUTCOME_KEYS), .02000000001)
            changed += probabilities != current["baseline"]
            if name in ("conditional_cover", "favorite_qualification"):
                self.assertEqual(max(probabilities, key=probabilities.get), "home_win")
        self.assertEqual(changed, len(inc.MODULES))

    def test_coldstart_uses_exact_baseline_and_no_old_labels(self):
        current, rows = learning_rows()
        for rows in (rows[:59], [], [dict(r, payload=dict(r["payload"], policy_version="old")) for r in rows]):
            model = inc.train(rows, current, "market_process")
            self.assertFalse(model["trained"])
            self.assertEqual(inc.candidate_probabilities(current, "market_process", model), current["baseline"])

    def test_guarded_selection_cannot_drop_original_mandatory_cover(self):
        p, _ = inputs()
        baseline = deepcopy(p)
        choice = inc.guarded_selection(p, {"home_win": .61, "draw": .24, "away_win": .15})
        self.assertTrue(set(p["selection_policy"]["selection_constraints"]["mandatory_labels"]).issubset(
            choice["mandatory_labels"]))
        self.assertGreaterEqual(len(choice["selection_codes"]), p["selection_policy"]["minimum_selection_count"])
        self.assertEqual(p, baseline)

    def test_freeze_and_render_share_immutable_paired_outputs(self):
        p, d = inputs()
        original = deepcopy(p)
        with TemporaryDirectory() as root:
            ref = inc.freeze(root, p, d, {})
            record = RevisionRepository(root).get_record(ref["record_id"])
            self.assertFalse(record["payload"]["formal_probabilities_changed"])
            self.assertEqual(set(record["payload"]["candidates"]), {*inc.MODULES, "combined"})
            self.assertTrue(all(not c["model_consumed"] for c in record["payload"]["candidates"].values()))
            self.assertEqual(p, original)
            inc.attach(root, p)
            first = deepcopy(p["new_information_shadow"])
            inc.attach(root, p)
            self.assertEqual(first, p["new_information_shadow"])
            seal(p, scope="candidate_observation")
            verified(p)
            p["new_information_shadow"]["candidates"]["combined"]["probabilities"]["draw"] += .01
            with self.assertRaisesRegex(ValueError, "integrity"):
                verified(p)

    def test_freeze_rejects_missing_markets_and_postkickoff_without_writing(self):
        for fault in ("markets", "clock"):
            p, d = inputs()
            with TemporaryDirectory() as root:
                if fault == "markets":
                    p["market_snapshot"].pop("大小球")
                    seal(p, scope="candidate_observation")
                    clock = None
                else:
                    clock = d["calculated"]["target"]["kickoff"]
                with self.assertRaisesRegex(ValueError, "gate"):
                    inc.freeze(root, p, d, {}, clock=clock)
                self.assertFalse(RevisionRepository(root).path.exists())

    def test_coldstart_preserves_exact_baseline_despite_roundoff(self):
        p, d = inputs()
        p["final_probabilities"] = {"home_win": .6200000000000001, "draw": .23, "away_win": .15}
        seal(p, scope="candidate_observation")
        with TemporaryDirectory() as root:
            ref = inc.freeze(root, p, d, {})
            body = RevisionRepository(root).get_record(ref["record_id"])["payload"]
        for name, row in body["candidates"].items():
            with self.subTest(name=name):
                self.assertFalse(row["model_consumed"])
                self.assertFalse(row["probability_adjustment_applied"])
                self.assertEqual(row["probabilities"], p["final_probabilities"])
        self.assertEqual(body["candidates"]["combined"]["ledger"]["final"], p["final_probabilities"])

    def test_metrics_use_real_1x2_and_direction_cost(self):
        m = inc.metrics({"home_win": .6, "draw": .25, "away_win": .15},
                        {"selection_codes": ["3", "1"]}, 2)
        self.assertEqual((m["hit"], m["top2"], m["coverage"], m["cost"]), (0, 0, 0, 2))
        self.assertAlmostEqual(m["brier"], .6**2+.25**2+.85**2)

    def test_review_waiting_does_not_enter_effect_denominator(self):
        p, d = inputs()
        with TemporaryDirectory() as root:
            inc.freeze(root, p, d, {})
            result = inc.review(root)
            self.assertEqual(result["waiting"], ["fotmob:456"])
            self.assertEqual(inc.report(root)["cohorts"], {})

    def test_raw_evidence_corruption_and_postcutoff_capture_rejected(self):
        with TemporaryDirectory() as root:
            raw = b"actual isolated source bytes"
            Path(root, "page.gz").write_bytes(gzip.compress(raw))
            source = {"raw_file": "page.gz", "sha256": hashlib.sha256(raw).hexdigest(),
                      "captured_at": "2099-11-07T18:00:00+08:00"}
            cutoff = inc.parse_time("2099-11-07T19:00:00+08:00")
            inc.validate_sources([source], root, cutoff=cutoff)
            Path(root, "page.gz").write_bytes(gzip.compress(b"changed bytes"))
            with self.assertRaisesRegex(ValueError, "hash_conflict"):
                inc.validate_sources([source], root, cutoff=cutoff)
            with self.assertRaisesRegex(ValueError, "cutoff"):
                inc.validate_sources([dict(source, captured_at=cutoff.isoformat())], root, cutoff=cutoff)

    def test_jingcai_unknown_sales_not_assumed_closed_at_22_or_23(self):
        p, d = inputs()
        company = deepcopy(p["market_snapshot"]["欧赔"]["companies"][0])
        company["company"] = "竞彩官方"
        p["market_snapshot"]["欧赔"]["companies"].append(company)
        target = dict(d["calculated"]["target"], baseline=p["final_probabilities"])
        with TemporaryDirectory() as root:
            process = inc.observe_process(RevisionRepository(root), dict(target, market_snapshot=p["market_snapshot"]),
                                          as_of=d["inputs"]["as_of"])
            f = inc.feature_bundle(p["market_snapshot"], target, {}, process)
        self.assertEqual(f["jingcai"]["phase"], "unknown")
        self.assertFalse(f["groups"]["jingcai_presale"]["available"])
        self.assertFalse(f["groups"]["jingcai_postsale"]["available"])
        self.assertTrue(f["groups"]["conditional_cover"]["available"])

    def test_native_jingcai_company_code_is_consumed_and_excluded_from_ordinary_market(self):
        p, d = inputs()
        company = deepcopy(p["market_snapshot"]["欧赔"]["companies"][0])
        company["company"] = "okooo:2"
        company["final"].update(provider_company_id="2", display_company="竞**方")
        p["market_snapshot"]["欧赔"]["companies"].append(company)
        target = dict(d["calculated"]["target"], baseline=p["final_probabilities"])
        with TemporaryDirectory() as root:
            process = inc.observe_process(RevisionRepository(root),
                dict(target, market_snapshot=p["market_snapshot"]), as_of=d["inputs"]["as_of"])
            f = inc.feature_bundle(p["market_snapshot"], target, {}, process)
        self.assertTrue(f["groups"]["conditional_cover"]["available"])
        self.assertTrue(f["groups"]["favorite_qualification"]["available"])
        self.assertEqual(f["jingcai"]["last_observed_quote"]["company"], "okooo:2")
        self.assertFalse(f["groups"]["jingcai_presale"]["available"])

    def test_fotmob_predicted_xi_not_consumed_as_confirmed_formation(self):
        p, d = inputs()
        target = dict(d["calculated"]["target"], baseline=p["final_probabilities"])
        context = {"match_context": {"identity_verified": True,
            "captured_at": p["market_snapshot"]["captured_at"], "confirmed_xi_available": False,
            "teams": {s: {"formation_observed": "4-3-3", "absences_available": True,
                         "unavailable_observations": [], "starter_ids": list(range(11))}
                      for s in ("home", "away")}}}
        with TemporaryDirectory() as root:
            process = inc.observe_process(RevisionRepository(root), dict(target, market_snapshot=p["market_snapshot"]),
                                          as_of=d["inputs"]["as_of"])
            f = inc.feature_bundle(p["market_snapshot"], target, context, process)
        self.assertTrue(f["groups"]["injury_observations"]["available"])
        self.assertFalse(f["groups"]["confirmed_lineup"]["available"])
        self.assertFalse(f["groups"]["formation"]["available"])

    def test_no_native_bundle_cannot_promote_caller_load_flag(self):
        p, d = inputs()
        target = dict(d["calculated"]["target"], baseline=p["final_probabilities"])
        with TemporaryDirectory() as root:
            process = inc.observe_process(RevisionRepository(root), dict(target, market_snapshot=p["market_snapshot"]),
                                          as_of=d["inputs"]["as_of"])
            f = inc.feature_bundle(p["market_snapshot"], target,
                {"cross_competition_load": {"available": True, "features": {"fake": 1}}}, process)
        self.assertFalse(f["groups"]["cross_competition_load"]["available"])

    def test_review_deduplicates_windows_and_scores_real_bound_result(self):
        p, d = inputs()
        with TemporaryDirectory() as root:
            ref = inc.freeze(root, p, d, {})
            repo = RevisionRepository(root)
            body = repo.get(ref["record_id"])
            # Advance the scoring clock; never backdate actual ledger registration.
            kickoff = inc.parse_time(body["target"]["kickoff"])
            repo.append("prematch_increment_inference", "isolated-completed", body)
            fact = {"native_event_id": "456", "league": "serie_a", "status": "finished",
                    "kickoff": kickoff.isoformat(), "score": {"home": 0, "away": 1},
                    "teams": {"home": {"team_id": "10"}, "away": {"team_id": "20"}}}
            evidence_dir = Path(root)/"result-evidence"
            evidence_dir.mkdir()
            raw = b"isolated native final score"
            (evidence_dir/"result.gz").write_bytes(gzip.compress(raw))
            # Move the source and ledger clocks together, never before completion.
            result_clock = kickoff+timedelta(hours=3)
            with patch("storage.revisions.datetime") as ledger_clock:
                ledger_clock.now.return_value = result_clock
                repo.append("prematch_information_result", "fotmob:456", {
                    "fact": fact, "evidence_directory": str(evidence_dir),
                    "source": {"captured_at": result_clock.isoformat(), "raw_file": "result.gz",
                               "sha256": hashlib.sha256(raw).hexdigest()}})
            with patch.object(inc, "datetime") as clock:
                clock.now.return_value = kickoff+timedelta(days=1)
                result = inc.review(root)
            self.assertEqual(result["failures"], [])
            scored = repo.list_records("prematch_increment_scored")
            self.assertEqual(len(scored), 1)
            self.assertEqual(scored[0]["payload"]["label"], 2)
            with patch.object(inc, "datetime") as clock:
                clock.now.return_value = kickoff+timedelta(days=1)
                inc.review(root)
            reports = inc.report(root)["cohorts"]
            self.assertEqual(len(reports), 1)
            self.assertEqual(next(iter(reports.values()))["combined"]["paired_n"], 1)
            self.assertFalse(next(iter(reports.values()))["combined"]["prospective_validation_passed"])


class PrematchInformationIntegrationTest(unittest.TestCase):
    def test_sales_source_does_not_infer_stop_from_numeric_code_or_scheduled_deadline(self):
        from collectors.jingcai_sales import parse_sales
        snapshot = {"league_code": "serie_a", "match_id": "123", "home_team": "H", "away_team": "A",
                    "kickoff": "2099-11-07T23:00:00+08:00"}
        row = {"matchId": "native", "leagueAbbName": "意甲", "homeTeamAbbName": "H",
               "awayTeamAbbName": "A", "matchDate": "2099-11-07", "matchTime": "23:00:00",
               "sellStatus": "0", "sellEndTime": "2099-11-07T22:00:00+08:00"}
        source = {"url": "official", "captured_at": "2099-11-07T22:30:00+08:00"}
        self.assertFalse(parse_sales({"matchList": [row]}, snapshot, source)["verified"])
        row["sellStatus"] = "stopped"
        self.assertFalse(parse_sales([row], snapshot, source)["verified"])
        row["actualStopTime"] = row["sellEndTime"]
        self.assertTrue(parse_sales([row], snapshot, source)["verified"])
        row["homeTeamAbbName"], row["awayTeamAbbName"] = "A", "H"
        self.assertFalse(parse_sales([row], snapshot, source)["verified"])

    def test_sales_access_failure_preserves_raw_and_suspends_source_without_retries(self):
        from collectors.jingcai_sales import capture_sales
        from collectors.fotmob_prematch import Capture
        p, _ = inputs()
        with TemporaryDirectory() as root, patch("collectors.jingcai_sales.requests.Session") as session:
            capture = Capture(Path(root)/"captured")
            response = session.return_value.__enter__.return_value.get.return_value
            response.status_code, response.content = 567, b"source access blocked"
            first = capture_sales(root, p["market_snapshot"], capture)
            second = capture_sales(root, p["market_snapshot"], capture)
            self.assertFalse(first["verified"])
            self.assertEqual(second["reason"], "official_sales_source_suspended")
            session.return_value.__enter__.return_value.get.assert_called_once()
            self.assertEqual(gzip.decompress((capture.root/first["source"]["raw_file"]).read_bytes()),
                             b"source access blocked")
            capture.session.close()

    def test_optional_sales_block_does_not_stop_native_context_polling(self):
        import daily_auto_predict as dap
        now = datetime.now(inc.BEIJING)
        match = {"match_id": "isolated", "league": "serie_a", "kickoff": now+timedelta(minutes=35),
                 "league_name": "意甲", "home_team": "A", "away_team": "B"}
        data = {"new_information_shadow": {"features": {"context": {
            "status": "captured", "jingcai_sales": {"reason": "official_sales_source_unavailable",
                                                   "source": {"http_status": 403}}}}}}
        with TemporaryDirectory() as root, patch.object(dap, "BASE_DIR", Path(root)), \
                patch.object(dap, "_predict_once", return_value=dap.PredictOutcome("ok", data, "")) as predict:
            dap.observe_prematch_information([match], set(), dap.SchedulerConfig())
            with patch.object(dap, "now_beijing", return_value=now+timedelta(minutes=10)):
                dap.observe_prematch_information([match], set(), dap.SchedulerConfig())
            self.assertEqual(predict.call_count, 2)

    def test_recoverable_transport_failure_can_run_next_bucket(self):
        import daily_auto_predict as dap
        now = datetime.now(inc.BEIJING)
        match = {"match_id": "isolated", "league": "serie_a", "kickoff": now+timedelta(minutes=35),
                 "league_name": "意甲", "home_team": "A", "away_team": "B"}
        with TemporaryDirectory() as root, patch.object(dap, "BASE_DIR", Path(root)), \
                patch.object(dap, "_predict_once",
                    return_value=dap.PredictOutcome("failed", {}, "transport timeout")) as predict:
            dap.observe_prematch_information([match], set(), dap.SchedulerConfig())
            with patch.object(dap, "now_beijing", return_value=now+timedelta(minutes=10)):
                dap.observe_prematch_information([match], set(), dap.SchedulerConfig())
            self.assertEqual(predict.call_count, 2)

    def test_scheduler_capture_is_independent_of_cards_and_bounded(self):
        import daily_auto_predict as dap
        now = datetime.now(inc.BEIJING)
        match = {"match_id": "isolated", "league": "serie_a", "kickoff": now+timedelta(minutes=30),
                 "league_name": "意甲", "home_team": "A", "away_team": "B"}
        with TemporaryDirectory() as root, patch.object(dap, "BASE_DIR", Path(root)), \
                patch.object(dap, "_predict_once", return_value=dap.PredictOutcome("ok", {}, "")) as predict, \
                patch.object(dap, "send_league_card") as send:
            dap.observe_prematch_information([match], set(), dap.SchedulerConfig())
            dap.observe_prematch_information([match], set(), dap.SchedulerConfig())
            predict.assert_called_once()
            self.assertTrue(predict.call_args.args[0]["shadow_only"])
            send.assert_not_called()

    def test_scheduler_postkickoff_and_access_block_do_not_retry(self):
        import daily_auto_predict as dap
        now = datetime.now(inc.BEIJING)
        match = {"match_id": "isolated", "league": "serie_a", "kickoff": now+timedelta(minutes=25),
                 "league_name": "意甲", "home_team": "A", "away_team": "B"}
        with TemporaryDirectory() as root, patch.object(dap, "BASE_DIR", Path(root)), \
                patch.object(dap, "_predict_once",
                    return_value=dap.PredictOutcome("failed", {}, "访问验证")) as predict:
            dap.observe_prematch_information([match], set(), dap.SchedulerConfig())
            with patch.object(dap, "now_beijing", return_value=now+timedelta(minutes=10)):
                dap.observe_prematch_information([match], set(), dap.SchedulerConfig())
            with patch.object(dap, "now_beijing", return_value=now+timedelta(minutes=26)):
                dap.observe_prematch_information([match], set(), dap.SchedulerConfig())
            predict.assert_called_once()

    def test_prepare_missing_baseline_does_not_collect_or_make_fake_probabilities(self):
        from domain.prematch_information import prepare
        with patch("domain.prematch_information.collect") as collect:
            result = {"prediction_blocked": True}
            self.assertEqual(prepare("unused", result), result)
            collect.assert_not_called()

    def test_domain_predictor_uses_online_prepare_for_direct_and_cli_calls(self):
        from domain.predictor import DomainPredictor
        with patch("domain.predictor.EnhancedPredictor", autospec=True) as factory, \
                patch("domain.prematch_information.prepare", side_effect=lambda root, result: result) as prepare:
            factory.return_value.base_dir = "isolated"
            factory.return_value.predict_match.return_value = {"candidate_receipt": {"id": "x"}}
            predictor = DomainPredictor()
            predictor.predict_match(home_team="A", away_team="B", league_code="serie_a")
            prepare.assert_called_once_with("isolated", {"candidate_receipt": {"id": "x"}})
            factory.return_value.predict_match.assert_called_once_with(
                home_team="A", away_team="B", league_code="serie_a")
