from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from domain.prediction_evidence import BEIJING
from domain.trial_review_learning import ingest_review, evaluate, sync_registered_reviews, KIND, PERIOD
from storage.revisions import RevisionRepository, digest


class TrialReviewLearningTest(unittest.TestCase):
    def test_protective_intervals_do_not_force_or_reverse_any_shift(self):
        from domain.trial_review_learning import bounded_prior_shift
        for p in (.001, .03, .5, .97, .999):
            for shift in (-.02, -.005, 0, .005, .02):
                actual = bounded_prior_shift(p, shift, minimum=.05, maximum=.95)
                self.assertLessEqual(abs(actual), abs(shift))
                self.assertGreaterEqual(actual * shift, 0)
                self.assertTrue(0 < p + actual < 1)
        self.assertEqual(bounded_prior_shift(.99, -.02, minimum=.05, maximum=.95), -.02)
        self.assertEqual(bounded_prior_shift(.99, .02, minimum=.05, maximum=.95), 0)

    def fixture(self, root, actual=(1, 1), *, postmatch_freeze=False):
        from test_fourteen_market_trial import FourteenMarketTrialTest
        from domain.fourteen_market_trial import verify_pages
        from domain.source_capture import capture_json_response
        from domain.okooo_native import FORMAT
        _, report = FourteenMarketTrialTest().delivery_fixture(root)
        day = (datetime.now(BEIJING) - timedelta(days=2)).date().isoformat()
        generated = day + "T10:00:00+08:00"
        now = datetime.now(BEIJING).isoformat()
        report.update(run_id="review_fixture", generated_at=generated)
        directory = Path(report["evidence_dir"]).parent / report["run_id"]
        directory.mkdir()
        report["evidence_dir"] = str(directory)
        repository = RevisionRepository(root)
        rows, scores, fixtures = [], [], []
        keys = ("issue", "slot", "match_id", "league_name", "home_team", "away_team",
                "match_date", "match_time")
        actual_label = f"{actual[0]}-{actual[1]}"
        for item in report["predictions"]:
            item["match_date"], item["match_time"] = day, "18:00"
            result = item["result"]
            result.update(match_date=day, match_time="18:00", timestamp=generated,
                          league_code="championship")
            snapshot = json.loads(Path(result["snapshot_path"]).read_text())
            snapshot["captured_at"] = generated
            for market in ("欧赔", "亚值", "大小球"):
                doc = snapshot[market]["current_quote_document"]
                dom = doc["body"].replace("2099-11-04", day)
                doc.update(body=dom, observed_dom=dom, first_seen_at=generated,
                           raw_sha256=hashlib.sha256(dom.encode()).hexdigest(),
                           observed_dom_sha256=hashlib.sha256(dom.encode()).hexdigest())
            path = directory / f"{item['slot']}.json"
            path.write_text(json.dumps(snapshot))
            result.update(snapshot_path=str(path), market_snapshot=snapshot,
                          snapshot_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                          source_page_checks=json.loads(json.dumps(verify_pages(snapshot, item, base_dir=root))),
                          score_projection={"totals_fit": {"line": 2.5, "target_over_price_weight": .52}})
            fixtures.append({key: item[key] for key in keys})
            url = f"https://m.okooo.com/match/history.php?MatchID={item['match_id']}"
            body = ('<div class="match-nav-content"><a href="/team/f1/">主队</a>'
                    f'<span class="date">{actual_label} (半0-0)</span><a href="/team/f2/">客队</a></div>'
                    f'<div class="tab-row"><a class="active" href="/match/history.php?MatchID={item["match_id"]}">数据</a></div>'
                    '<script>var matchStatusGlobal="1";</script>').encode()
            response = SimpleNamespace(content=body, status_code=200, url=url,
                                       raise_for_status=lambda: None)
            _, source = capture_json_response(response, base_dir=root, provider="okooo",
                source_url=url, entity="match:" + item["match_id"], document_format=FORMAT)
            rows.append({"slot": item["slot"], "match_id": item["match_id"], "actual_score": actual_label,
                         "final_result_evidence": {"source_response": source}})
            scores.append({"slot": item["slot"], "home": actual[0], "away": actual[1]})
        with patch("storage.revisions.datetime") as ledger_clock:
            ledger_clock.now.return_value = datetime.fromisoformat(now if postmatch_freeze else generated)
            run = repository.append("fourteen_issue_trial_run", report["run_id"],
                {"run_id": report["run_id"], "issue": report["issue"], "generated_at": generated,
                 "matches": fixtures})
            report["trial_run_reference"] = {k: run[k] for k in ("record_id", "payload_hash")}
            for item, fixture in zip(report["predictions"], fixtures):
                result = item["result"]
                frozen = directory / f"decision_{item['slot']}.json"
                frozen.write_text(json.dumps(result))
                item["decision_sha256"] = hashlib.sha256(frozen.read_bytes()).hexdigest()
                ref = repository.append("fourteen_issue_trial_decision", f"{report['run_id']}:{item['slot']}",
                    {"run_reference": report["trial_run_reference"], "fixture": fixture, "result": result})
                item["decision_reference"] = {k: ref[k] for k in ("record_id", "payload_hash")}
        prediction = Path(root) / "prediction.json"
        prediction.write_text(json.dumps(report))
        review = {"schema": "fourteen_postmatch_review_v1", "issue": report["issue"],
            "run_id": report["run_id"], "generated_at": now,
            "frozen_prediction_path": str(prediction),
            "frozen_prediction_sha256": hashlib.sha256(prediction.read_bytes()).hexdigest(),
            "matches": rows, "official_result_evidence": {
                "issue": report["issue"], "period": PERIOD, "observed_at": now,
                "source_url": "https://www.lottery.gov.cn/cz/index.html",
                "announcement_url": f"https://pdf.sporttery.cn/100/{report['issue']}/{report['issue']}.pdf",
                "scores": scores}}
        review_path = Path(root) / "review.json"
        review_path.write_text(json.dumps(review))
        return review_path, report

    def query(self, root, **overrides):
        tomorrow = (datetime.now(BEIJING) + timedelta(days=1)).date().isoformat()
        params = dict(league_code="championship", league_name="英冠",
                      match_date=tomorrow, as_of_time=datetime.now(BEIJING).isoformat(),
                      match_id="999", enabled=True)
        params.update(overrides)
        return evaluate(root, {"home_win": .6, "draw": .25, "away_win": .15}, **params)

    def test_verified_batch_is_idempotent_and_prior_day_gated(self):
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root)
            first, again = ingest_review(root, path), ingest_review(root, path)
            self.assertEqual(first, again)
            self.assertEqual(len(RevisionRepository(root).list_records(KIND)), 14)
            tomorrow, diagnostic = self.query(root)
            self.assertEqual(diagnostic["eligible_count"], 14)
            self.assertGreater(tomorrow["draw"], .25)
            self.assertLessEqual(tomorrow["draw"], .255)
            self.assertLess(tomorrow["home_win"], .6)
            self.assertLessEqual(sum(abs(tomorrow[k] - p) for k, p in
                {"home_win": .6, "draw": .25, "away_win": .15}.items()) / 2, .005 + 1e-12)
            self.assertAlmostEqual(sum(tomorrow.values()), 1)
            self.assertAlmostEqual(diagnostic["requested_over_weight_shift"], -.02)
            today = datetime.now(BEIJING).date().isoformat()
            original, rejected = self.query(root, match_date=today)
            self.assertEqual(original["draw"], .25)
            self.assertEqual(rejected["eligible_count"], 0)
            self.assertEqual(self.query(root, league_name="欧冠")[1]["eligible_count"], 0)
            self.assertEqual(self.query(root, match_id="1")[1]["eligible_count"], 13)
            formal, diagnostic = self.query(root, enabled=False)
            self.assertEqual(formal["draw"], .25)
            self.assertFalse(diagnostic["applied"])
            self.assertEqual(sync_registered_reviews(root)["verified_count"], 14)
            self.assertEqual(len(RevisionRepository(root).list_records(KIND)), 14)

    def test_final_member_conflict_rolls_back_entire_batch(self):
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root)
            review = json.loads(path.read_text())
            review["official_result_evidence"]["scores"][-1]["away"] = 2
            path.write_text(json.dumps(review))
            with self.assertRaisesRegex(ValueError, "score_conflict"):
                ingest_review(root, path)
            self.assertEqual(RevisionRepository(root).list_records(KIND), [])

    def test_extreme_market_draw_probability_never_forces_a_larger_shift(self):
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root)
            ingest_review(root, path)
            tomorrow = (datetime.now(BEIJING) + timedelta(days=1)).date().isoformat()
            for p in ({"home_win": .99, "draw": .001, "away_win": .009},
                      {"home_win": .05, "draw": .9, "away_win": .05}):
                with self.subTest(p=p):
                    candidate, diagnostic = evaluate(root, p, league_code="championship",
                        league_name="英冠", match_date=tomorrow,
                        as_of_time=datetime.now(BEIJING).isoformat(), enabled=True)
                    self.assertLessEqual(abs(candidate["draw"] - p["draw"]), .005 + 1e-12)
                    self.assertGreaterEqual(candidate["draw"], p["draw"])
                    self.assertAlmostEqual(sum(candidate.values()), 1)
                    self.assertTrue(all(v > 0 for v in candidate.values()))

    def test_changed_frozen_evidence_invalidates_registered_feedback(self):
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root)
            ingest_review(root, path)
            frozen = Path(report["evidence_dir"]) / "decision_14.json"
            frozen.write_text("{}")
            self.assertEqual(sync_registered_reviews(root)["status"], "failed")
            self.assertEqual(self.query(root)[1]["eligible_count"], 0)

    def test_postmatch_ledger_freeze_cannot_be_admitted_with_predated_body(self):
        with tempfile.TemporaryDirectory() as root:
            path, _ = self.fixture(root, postmatch_freeze=True)
            with self.assertRaisesRegex(ValueError, "freeze_not_prospective"):
                ingest_review(root, path)
            self.assertEqual(RevisionRepository(root).list_records(KIND), [])

    def test_exact_source_restoration_recovers_and_repeated_failure_invalidates_again(self):
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root)
            ingest_review(root, path)
            frozen = Path(report["evidence_dir"]) / "decision_14.json"
            original = frozen.read_bytes()
            frozen.unlink()
            self.assertEqual(sync_registered_reviews(root)["status"], "failed")
            self.assertEqual(self.query(root)[1]["eligible_count"], 0)
            frozen.write_bytes(original)
            self.assertEqual(sync_registered_reviews(root)["verified_count"], 14)
            self.assertEqual(self.query(root)[1]["eligible_count"], 14)
            frozen.unlink()
            self.assertEqual(sync_registered_reviews(root)["status"], "failed")
            self.assertEqual(self.query(root)[1]["eligible_count"], 0)
            self.assertEqual(len(RevisionRepository(root).list_records(
                "fourteen_trial_review_invalidation")), 2)

    def test_future_invalidation_and_conflict_do_not_change_historical_asof(self):
        from domain.trial_review_learning import VALIDATION_KIND
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root)
            ingest_review(root, path)
            past = datetime.now(BEIJING)
            before = self.query(root, as_of_time=past.isoformat())[1]
            repository = RevisionRepository(root)
            source = repository.list_records("fourteen_trial_review_source")[0]
            reference = {k: source[k] for k in ("record_id", "payload_hash")}
            with patch("storage.revisions.datetime") as clock:
                clock.now.return_value = past + timedelta(seconds=2)
                repository.append("fourteen_trial_review_invalidation", report["run_id"],
                    {"source_reference": reference, "reason": "temporary_missing"})
                changed = deepcopy(repository.list_records(KIND)[0]["payload"])
                changed["actual_score"] = [9, 0]
                repository.append(KIND, changed["match_id"], changed)
            after = self.query(root, as_of_time=past.isoformat())[1]
            self.assertEqual(before["eligible_count"], 14)
            self.assertEqual(before["input_digest"], after["input_digest"])
            self.assertEqual(self.query(root, as_of_time=(past + timedelta(seconds=3)).isoformat()
                                      )[1]["eligible_count"], 0)
            # A validation of a different source revision cannot restore this one.
            with patch("storage.revisions.datetime") as clock:
                clock.now.return_value = past + timedelta(seconds=4)
                repository.append(VALIDATION_KIND, report["run_id"],
                    {"source_reference": {"record_id": "other", "payload_hash": "other"}})
            self.assertEqual(self.query(root, as_of_time=(past + timedelta(seconds=5)).isoformat()
                                      )[1]["eligible_count"], 0)

    def test_research_does_not_score_postmatch_challengers_from_legacy_cases(self):
        from domain.lightweight_score_projection import project_lightweight_scores
        from domain.trial_validation import freeze_validation_variants
        from scripts.research.research_trial_home_pace import audit
        with tempfile.TemporaryDirectory() as source_root, tempfile.TemporaryDirectory() as target_root:
            path, report = self.fixture(source_root)
            ingest_review(source_root, path)
            original = RevisionRepository(source_root)
            target = RevisionRepository(target_root)
            run_payload = original.get(report["trial_run_reference"]["record_id"])
            run = target.append("fourteen_issue_trial_run", report["run_id"], run_payload)
            run_reference = {k: run[k] for k in ("record_id", "payload_hash")}
            source = original.list_records("fourteen_trial_review_source")[0]
            registered = target.append("fourteen_trial_review_source", report["run_id"], source["payload"])
            for record in original.list_records(KIND):
                case = deepcopy(record["payload"])
                decision = deepcopy(original.get(case["decision_reference"]["record_id"]))
                frozen = decision["result"]
                p = frozen["final_probabilities"]
                projection = project_lightweight_scores(p, 2.5, .52, league_code="championship")
                frozen["score_projection"] = projection
                frozen["trial_validation"] = freeze_validation_variants(
                    p, .52, p, projection, league_code="championship", line=2.5)
                decision["run_reference"] = run_reference
                late = target.append("fourteen_issue_trial_decision",
                    f"{report['run_id']}:{decision['fixture']['slot']}", decision)
                case.update(run_reference=run_reference,
                    decision_reference={k: late[k] for k in ("record_id", "payload_hash")},
                    source_reference={k: registered[k] for k in ("record_id", "payload_hash")})
                target.append(KIND, case["match_id"], case)
            checked = audit(target_root)
            self.assertEqual(checked["rejected_nonprospective_frozen_controls"], 14)
            for arm in ("current", "tail_home", "tail_away", "market"):
                self.assertEqual(checked["frozen_controls"]["championship"][arm]["count"], 0)
            self.assertEqual(self.query(target_root)[1]["eligible_count"], 0)

    def test_valid_new_source_is_not_permanently_blocked_by_old_source(self):
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root)
            ingest_review(root, path)
            frozen = Path(report["evidence_dir"]) / "decision_14.json"
            original = frozen.read_bytes()
            frozen.unlink()
            sync_registered_reviews(root)
            frozen.write_bytes(original)
            review = json.loads(path.read_text())
            review["generated_at"] = datetime.now(BEIJING).isoformat()
            path.write_text(json.dumps(review))
            ingest_review(root, path)
            self.assertEqual(self.query(root)[1]["eligible_count"], 14)
            self.assertEqual(len(RevisionRepository(root).list_records(KIND)), 28)

    def test_source_less_legacy_cases_are_not_admitted(self):
        with tempfile.TemporaryDirectory() as source_root, tempfile.TemporaryDirectory() as target_root:
            path, _ = self.fixture(source_root)
            ingest_review(source_root, path)
            original, target = RevisionRepository(source_root), RevisionRepository(target_root)
            run = original.list_records("fourteen_issue_trial_run")[-1]
            with patch("storage.revisions.datetime") as clock:
                clock.now.return_value = datetime.fromisoformat(run["recorded_at"])
                copied_run = target.append("fourteen_issue_trial_run", run["entity"], run["payload"])
            for original_case in original.list_records(KIND):
                case = deepcopy(original_case["payload"])
                decision = original.get_record(case["decision_reference"]["record_id"])
                payload = deepcopy(decision["payload"])
                payload["run_reference"] = {k: copied_run[k] for k in ("record_id", "payload_hash")}
                with patch("storage.revisions.datetime") as clock:
                    clock.now.return_value = datetime.fromisoformat(decision["recorded_at"])
                    copied = target.append("fourteen_issue_trial_decision", decision["entity"], payload)
                case.update(run_reference=payload["run_reference"],
                            decision_reference={k: copied[k] for k in ("record_id", "payload_hash")})
                case.pop("source_reference")
                target.append(KIND, case["match_id"], case)
            self.assertEqual(self.query(target_root)[1]["eligible_count"], 0)

    def test_equal_recorded_times_follow_explicit_recovery_chain(self):
        from domain.trial_review_learning import _append_validation_state, review_validation_states, VALIDATION_KIND
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root)
            ingest_review(root, path)
            repository = RevisionRepository(root)
            source = repository.list_records("fourteen_trial_review_source")[0]
            stamp = datetime.now(BEIJING)
            with patch("storage.revisions.datetime") as clock:
                clock.now.return_value = stamp
                with repository.transaction() as connection:
                    _append_validation_state(repository, connection, source, valid=False, reason="missing")
                with repository.transaction() as connection:
                    _append_validation_state(repository, connection, source, valid=True)
            key = (report["run_id"], digest({k: source[k] for k in ("record_id", "payload_hash")}))
            self.assertEqual(review_validation_states(repository, stamp.isoformat())[key]["kind"], VALIDATION_KIND)
            self.assertEqual(self.query(root)[1]["eligible_count"], 14)

    def test_case_binding_rejects_wrong_member_and_changed_frozen_inputs(self):
        from domain.trial_review_learning import _case_source_binding
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root)
            ingest_review(root, path)
            repository = RevisionRepository(root)
            record = repository.list_records(KIND)[0]
            case = record["payload"]
            run = repository.get_record(case["run_reference"]["record_id"])
            source = repository.get_record(case["source_reference"]["record_id"])
            self.assertTrue(_case_source_binding(repository, case, run, source))
            repository.append(KIND, "different_entity", case)
            self.assertEqual(self.query(root)[1]["eligible_count"], 14)
            for mutation in ({"match_id": "999"}, {"frozen_line": 3.5},
                             {"frozen_probabilities": {"home_win": .8, "draw": .1, "away_win": .1}},
                             {"actual_score": [9, 0]}, {"source_response": {}}):
                with self.subTest(mutation=mutation):
                    self.assertFalse(_case_source_binding(repository, {**case, **mutation}, run, source))

    def test_no_stale_cache_and_conflicting_event_is_quarantined(self):
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root)
            ingest_review(root, path)
            repository = RevisionRepository(root)
            case = deepcopy(repository.list_records(KIND)[0]["payload"])
            before = self.query(root)[1]
            case["actual_score"] = [2, 1]
            repository.append(KIND, case["match_id"], case)
            after = self.query(root)[1]
            self.assertEqual(after["eligible_count"], 13)
            self.assertNotEqual(before["input_digest"], after["input_digest"])
            self.assertEqual(after["rejected"]["conflicting_event_quarantined"], 1)

    def test_real_prediction_chain_consumes_feedback_and_preserves_marginals(self):
        from domain.lightweight_prediction import build_lightweight_prediction_result
        from test_lightweight_memory_prediction import LightweightMemoryPredictionTest
        from domain.market_score_projection import project_market_scores
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root)
            ingest_review(root, path)
            snapshot = LightweightMemoryPredictionTest()._snapshot()
            tomorrow = (datetime.now(BEIJING) + timedelta(days=1)).date().isoformat()
            kwargs = dict(snapshot=snapshot, league_code="championship", league_name="英冠",
                          home_team="主队", away_team="客队", match_date=tomorrow,
                          match_time="18:00", match_id="999", base_dir=root)
            with patch("storage.archive.PredictionArchiveStore.load", return_value={}), patch(
                    "domain.publication.complete_risk_review", side_effect=lambda result, **kw: result):
                baseline = build_lightweight_prediction_result(**kwargs)
                adjusted = build_lightweight_prediction_result(**kwargs, issue_market_trial=True)
            self.assertGreater(adjusted["final_probabilities"]["draw"],
                               baseline["final_probabilities"]["draw"])
            self.assertLessEqual(sum(abs(adjusted["final_probabilities"][k] -
                baseline["final_probabilities"][k]) for k in baseline["final_probabilities"]) / 2,
                .005 + 1e-12)
            self.assertEqual(adjusted["market_snapshot"], baseline["market_snapshot"])
            self.assertLess(sum(adjusted["score_projection"]["goal_intensities"].values()),
                            sum(baseline["score_projection"]["goal_intensities"].values()))
            projection = adjusted["score_projection"]
            rates = projection["goal_intensities"]
            check = project_market_scores(rates["home"], rates["away"],
                list(adjusted["final_probabilities"].values()))
            self.assertEqual(check["global_top3"], projection["global_top3"])
            self.assertIn("复盘14场", adjusted["retrieved_memory_explanation"])
            from domain.fourteen_issue_prediction import _note_summary
            self.assertIn("前日复盘候选", _note_summary(adjusted))
            self.assertIn("补防平", _note_summary(adjusted))
            self.assertFalse(adjusted["production_qualified"])

    def test_home_and_tail_need_three_events_and_formal_path_is_observation_only(self):
        from domain.trial_review_learning import calibrate_home_and_pace
        p = {"home_win": .6, "draw": .25, "away_win": .15}
        cases = [{"payload": {"actual_score": [0, 6], "frozen_probabilities": p,
                             "frozen_line": 2.5, "frozen_over_target": .5,
                             "league_code": "championship"}} for _ in range(3)]
        for n in (0, 1, 2):
            diagnostic = calibrate_home_and_pace(cases[:n], p, enabled=True)
            self.assertEqual(diagnostic["requested_home_shift"], 0)
            self.assertEqual(diagnostic["pace_mixture"], 0)
        diagnostic = calibrate_home_and_pace(cases, p, enabled=True)
        self.assertLess(diagnostic["requested_home_shift"], 0)
        self.assertLessEqual(abs(diagnostic["requested_home_shift"]), .005)
        self.assertGreater(diagnostic["pace_mixture"], 0)
        self.assertLessEqual(diagnostic["pace_mixture"], .15 * 3 / 43)
        observation = calibrate_home_and_pace(cases, p, enabled=False)
        self.assertEqual(observation["pace_mixture"], 0)
        self.assertFalse(diagnostic["validated_improvement"])

    def test_future_result_availability_and_registration_are_not_historical_features(self):
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root, actual=(0, 6))
            ingest_review(root, path)
            before = datetime.now(BEIJING) - timedelta(days=1)
            p, diagnostic = self.query(root, match_date=(before + timedelta(days=3)).date().isoformat(),
                                       as_of_time=before.isoformat())
            self.assertEqual(diagnostic["eligible_count"], 0)
            self.assertEqual(p, {"home_win": .6, "draw": .25, "away_win": .15})

    def test_tail_learning_reaches_real_prediction_and_freeze_stays_unchanged(self):
        from domain.lightweight_prediction import build_lightweight_prediction_result
        from test_lightweight_memory_prediction import LightweightMemoryPredictionTest
        from domain.lightweight_score_projection import projected_score_probability
        with tempfile.TemporaryDirectory() as root:
            path, report = self.fixture(root, actual=(0, 6))
            ingest_review(root, path)
            frozen = Path(report["evidence_dir"]) / "decision_1.json"
            original = frozen.read_bytes()
            kwargs = dict(snapshot=LightweightMemoryPredictionTest()._snapshot(),
                league_code="championship", league_name="英冠", home_team="主队", away_team="客队",
                match_date=(datetime.now(BEIJING) + timedelta(days=1)).date().isoformat(),
                match_time="18:00", match_id="999", base_dir=root)
            with patch("storage.archive.PredictionArchiveStore.load", return_value={}), patch(
                    "domain.publication.complete_risk_review", side_effect=lambda result, **kw: result):
                adjusted = build_lightweight_prediction_result(**kwargs, issue_market_trial=True)
            projection = adjusted["score_projection"]
            self.assertGreater(projection["pace_mixture"], 0)
            self.assertEqual(adjusted["score_probability_semantics"], "market_implied_shared_pace_v2")
            self.assertLess(projection["maximum_marginal_error"], 1e-12)
            for score, probability in adjusted["top_scores"]:
                self.assertAlmostEqual(probability, projected_score_probability(
                    projection, list(map(int, score.split("-")))), places=10)
            self.assertEqual(frozen.read_bytes(), original)
            from domain.fourteen_issue_prediction import _score_summary, _note_summary
            self.assertIn("%", _score_summary(adjusted))
            self.assertIn("比分节奏混合", _note_summary(adjusted))


class TrialReviewConsumerBindingTest(unittest.TestCase):
    """Exercise actual consumers, including old cases without validation arms."""
    fixture = TrialReviewLearningTest.fixture
    query = TrialReviewLearningTest.query

    def test_audit_and_learning_reject_wrong_frozen_result_members(self):
        from copy import deepcopy
        from scripts.research.research_trial_home_pace import audit
        from storage.revisions import digest
        with tempfile.TemporaryDirectory() as root:
            path, _ = self.fixture(root)
            ingest_review(root, path)
            repository = RevisionRepository(root)
            record = repository.list_records(KIND)[0]
            decision = repository.get_record(record["payload"]["decision_reference"]["record_id"])
            lookup = RevisionRepository.get_record
            listing = RevisionRepository.list_records
            for key, value in (("home_team", "WRONG_MEMBER"), ("match_id", "wrong"),
                               ("issue_slot", 99), ("match_date", "2000-01-01")):
                with self.subTest(key=key):
                    changed = deepcopy(decision)
                    changed["payload"]["result"].pop("trial_validation", None)
                    changed["payload"]["result"][key] = value
                    changed["payload_hash"] = digest(changed["payload"])
                    case = deepcopy(record)
                    case["payload"]["decision_reference"]["payload_hash"] = changed["payload_hash"]
                    case["payload_hash"] = digest(case["payload"])
                    def get(repo, rid):
                        return changed if rid == changed["record_id"] else lookup(repo, rid)
                    def records(repo, kind):
                        return [case] if kind == KIND else listing(repo, kind)
                    with patch.object(RevisionRepository, "get_record", new=get), patch.object(
                            RevisionRepository, "list_records", new=records):
                        self.assertEqual(self.query(root)[1]["eligible_count"], 0)
                        result = audit(root)
                        self.assertEqual(result["registered_events"], 0)
                        self.assertEqual(result["baseline"]["count"], 0)
                        self.assertEqual(result["candidate"]["count"], 0)

    def test_old_case_residuals_are_checked_against_bound_split_stakes(self):
        from copy import deepcopy
        from domain.trial_review_learning import _case_source_binding
        from domain.totals_settlement import settle_totals
        from storage.revisions import digest
        with tempfile.TemporaryDirectory() as root:
            path, _ = self.fixture(root, actual=(1, 1))
            ingest_review(root, path)
            repository = RevisionRepository(root)
            record = repository.list_records(KIND)[0]
            case = deepcopy(record["payload"])
            case.pop("source_reference", None)
            run = repository.get_record(case["run_reference"]["record_id"])
            source = repository.list_records("fourteen_trial_review_source")[0]
            decision = repository.get_record(case["decision_reference"]["record_id"])
            lookup = repository.get_record
            for line in (1.5, 1.75, 2.0, 2.25, 2.5):
                with self.subTest(line=line):
                    changed = deepcopy(decision)
                    changed["payload"]["result"]["score_projection"]["totals_fit"]["line"] = line
                    changed["payload_hash"] = digest(changed["payload"])
                    valid = deepcopy(case)
                    valid["decision_reference"]["payload_hash"] = changed["payload_hash"]
                    valid["frozen_line"] = line
                    units = settle_totals(2, line, "over")["units"]
                    valid["over_residual"] = max(units, 0) - valid["frozen_over_target"] * abs(units)
                    valid["settled_stake"] = abs(units)
                    with patch.object(repository, "get_record", side_effect=lambda rid:
                                      changed if rid == changed["record_id"] else lookup(rid)):
                        self.assertTrue(_case_source_binding(repository, valid, run, source))
                        for key in ("draw_residual", "over_residual", "settled_stake"):
                            for invalid in (-100.0, float("nan"), float("inf"), "unknown"):
                                bad = deepcopy(valid)
                                bad[key] = invalid
                                self.assertFalse(_case_source_binding(repository, bad, run, source))


if __name__ == "__main__":
    unittest.main()
