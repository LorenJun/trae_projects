"""Ordinary frozen decisions: independent admission, native scores and revisions."""
from copy import deepcopy
from datetime import datetime, timedelta
import gzip
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import domain.freeze_scoring as scoring
from domain.prematch_freeze import FREEZE_DIR, freeze_prematch
from domain.prediction_evidence import BEIJING
from domain.selection_decision import finalize_formal, seal, sha
from storage.revisions import RevisionRepository
import test_decision_integration as fixture


class FreezeScoringTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = RevisionRepository(self.base)
        self.kickoff = datetime(2026, 11, 8, 22, tzinfo=BEIJING)
        self.now = self.kickoff-timedelta(minutes=56)
        owner = self
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return owner.now.astimezone(tz) if tz else owner.now
        for name in ("domain.prematch_freeze.datetime", "storage.revisions.datetime",
                     "domain.freeze_scoring.datetime"):
            p = patch(name, Clock)
            p.start()
            self.addCleanup(p.stop)
        source = fixture.result()
        self.target = {"id": "fotmob:456", "league": "la_liga", "season": "2026",
                       "date": "2026-11-08", "kickoff": self.kickoff.isoformat(),
                       "home_id": "10", "away_id": "20"}
        self.direction = {"inputs": {"snapshot": source["market_snapshot"],
                                     "as_of": self.now.isoformat()},
                          "calculated": {"target": self.target}}
        ref = self.repo.append("league_market_inference_receipt", "fotmob:456", self.direction)
        source["candidate_trial_refs"] = {"direction": {k: ref[k] for k in ("record_id", "payload_hash")}}
        self.source = finalize_formal(source)
        self.now = self.kickoff-timedelta(minutes=55)
        match = {"league": "la_liga", "home_team": "A", "away_team": "B",
                 "match_date": "2026-11-08", "match_time": "22:00", "match_id": "internal100",
                 "external_match_id": "100", "kickoff": self.kickoff}
        self.path = freeze_prematch(self.base, match, "ok", "", self.source,
                                   self.kickoff-timedelta(minutes=58))
        self.record = json.loads(self.path.read_text())
        self.fact = {"native_event_id": "456", "league": "la_liga", "native_season": "2026",
                     "status": "finished", "kickoff": self.kickoff.isoformat(),
                     "teams": {"home": {"team_id": "10"}, "away": {"team_id": "20"}},
                     "score": {"home": 0, "away": 1}}

    def run_review(self, **kwargs):
        options = dict(protocol_name="actual_T60", minimum_minutes=50, maximum_minutes=60,
                       as_of=self.now.isoformat())
        options.update(kwargs)
        return scoring.review(self.base, **options)

    def publish_result(self, fact=None, *, raw=b"isolated native result"):
        self.now = self.kickoff+timedelta(hours=3)
        directory = self.base/"evidence"
        directory.mkdir(exist_ok=True)
        (directory/"result.gz").write_bytes(gzip.compress(raw))
        evidence = {"fact": deepcopy(fact or self.fact), "evidence_directory": str(directory),
                    "source": {"captured_at": self.now.isoformat(), "raw_file": "result.gz",
                               "sha256": hashlib.sha256(raw).hexdigest()}}
        self.repo.append("prematch_information_result", self.target["id"], evidence)
        self.now += timedelta(minutes=1)
        return evidence

    def rewrite(self, record, name=None):
        path = self.path if name is None else self.path.parent/name
        path.write_text(json.dumps(record))
        return path

    def test_score_uses_saved_choices_and_probabilities(self):
        self.publish_result()
        with patch("domain.selection_policy.build_selection_policy", side_effect=AssertionError("recomputed")):
            report = self.run_review()
        row = report["records"][0]
        self.assertEqual(row["status"], "scored")
        self.assertEqual(row["label"], 2)
        self.assertAlmostEqual(row["metrics"]["nll"], -__import__("math").log(.11))
        self.assertEqual(row["metrics"]["hit"], 0)
        self.assertEqual(row["metrics"]["top2"], 0)
        self.assertEqual(row["metrics"]["cost"], len(self.record["decision"]["selection_policy"]["selection_codes"]))
        self.assertFalse(report["production_qualified"])
        self.assertEqual(row["score_period"], "provider_unspecified")
        self.assertEqual(row["result_qualification"], {
            "score_period": "provider_unspecified",
            "formal_result_write_eligible": False,
            "reason": "90minute_score_period_unproven",
        })
        self.assertEqual(report["result_qualification_counts"],
                         {"90minute_score_period_unproven": 1})
        self.assertEqual(report["formal_result_write_eligible_n"], 0)

    def test_pending_and_unfinished_are_outside_score_denominator(self):
        report = self.run_review()
        self.assertEqual(report["status_counts"], {"waiting": 1})
        self.assertEqual(report["scored_n"], 0)
        self.publish_result(self.fact | {"status": "scheduled"})
        self.assertEqual(self.run_review()["status_counts"], {"waiting": 1})

    def test_repeated_scoring_and_result_corrections_preserve_one_denominator(self):
        self.publish_result()
        self.run_review()
        self.run_review()
        self.assertEqual(len(self.repo.list_records("prematch_decision_scored")), 1)
        self.publish_result(self.fact | {"score": {"home": 1, "away": 0}}, raw=b"corrected native result")
        report = self.run_review()
        self.assertEqual(report["scored_n"], 1)
        self.assertEqual(report["records"][0]["metrics"]["hit"], 1)
        self.assertEqual(len(self.repo.list_records("prematch_decision_scored")), 2)

    def test_invalidated_result_does_not_reuse_previous_score(self):
        self.publish_result()
        self.run_review()
        self.publish_result(self.fact | {"teams": {"home": {"team_id": "20"}, "away": {"team_id": "10"}}})
        report = self.run_review()
        self.assertEqual(report["scored_n"], 0)
        self.assertEqual(report["status_counts"], {"scoring_rejected": 1})

    def test_result_identity_and_score_validation(self):
        for patch_fact in ({"native_event_id": "999"}, {"native_season": "2025"},
                           {"league": "serie_a"}, {"kickoff": (self.kickoff+timedelta(minutes=1)).isoformat()},
                           {"score": {"home": None, "away": 0}}, {"score": {"home": -1, "away": 0}}):
            with self.subTest(patch_fact=patch_fact), self.assertRaises(ValueError):
                scoring.score_decision(self.record, self.fact | patch_fact, self.target,
                                       as_of=(self.kickoff+timedelta(days=1)).isoformat())
        with self.assertRaisesRegex(ValueError, "time_conflict"):
            scoring.score_decision(self.record, self.fact, self.target, as_of=self.kickoff.isoformat())

    def test_probability_formats_and_invalid_values(self):
        for probs in ([.65, .24, .11], {"主胜": .65, "平局": .24, "客胜": .11}):
            changed = deepcopy(self.record)
            changed["probabilities"] = probs
            changed["decision"]["result"][changed["decision"]["probability_source"]] = probs
            # The score helper still verifies the original seal; resign explicit fixture inputs.
            seal(changed["decision"]["result"])
            self.assertEqual(scoring.score_decision(changed, self.fact, self.target,
                as_of=(self.kickoff+timedelta(days=1)).isoformat())["metrics"]["hit"], 0)
        for probs in ([.65, .24, .2], [True, 0, 0], [float("nan"), .5, .5], {"wrong": 1}):
            changed = deepcopy(self.record)
            changed["probabilities"] = probs
            changed["decision"]["result"][changed["decision"]["probability_source"]] = probs
            with self.assertRaises(ValueError):
                scoring.score_decision(changed, self.fact, self.target,
                                       as_of=(self.kickoff+timedelta(days=1)).isoformat())

    def test_raw_result_tampering_and_missing_source_are_rejected(self):
        evidence = self.publish_result()
        (Path(evidence["evidence_directory"])/"result.gz").write_bytes(gzip.compress(b"tampered"))
        self.assertEqual(self.run_review()["status_counts"], {"scoring_rejected": 1})
        self.repo.append("prematch_information_result", self.target["id"], {"fact": self.fact})
        self.assertEqual(self.run_review()["status_counts"], {"scoring_rejected": 1})

    def test_normal_time_cannot_be_claimed_without_raw_period_evidence(self):
        self.publish_result(self.fact | {"score_period": "normaltime"})
        report = self.run_review()
        self.assertEqual(report["status_counts"], {"scoring_rejected": 1})
        self.assertIn("raw_evidence_missing", report["records"][0]["scoring_error"])
        qualification = scoring.result_qualification("normaltime")
        self.assertTrue(qualification["normal_time_proven"])
        self.assertFalse(qualification["formal_result_write_eligible"])

    def test_verified_freeze_registers_only_facts_and_preserves_existing_status(self):
        from runtime.result_sync import register_frozen_result_sync, _load_registry
        changed = deepcopy(self.record)
        match_id = "la_liga_20261108_A_B"
        changed["match"]["match_id"] = match_id
        changed["decision"]["match"] = deepcopy(changed["match"])
        changed["decision_sha256"] = sha(changed["decision"])
        entry = register_frozen_result_sync(self.base, changed, freeze_path=self.path)
        self.assertTrue(entry["result_only"])
        self.assertEqual(entry["native_target"], self.target["id"])
        self.assertFalse(entry["production_qualification_granted"])
        self.assertNotIn("prediction", entry)
        self.assertEqual(register_frozen_result_sync(self.base, changed, freeze_path=self.path), entry)
        damaged = deepcopy(changed)
        damaged["decision_sha256"] = "invalid"
        self.assertEqual(register_frozen_result_sync(self.base, damaged, freeze_path=self.path), {})
        self.assertEqual(len(_load_registry(self.base)), 1)

    def test_future_result_revision_is_not_visible(self):
        self.publish_result()
        self.assertEqual(self.run_review(as_of=(self.kickoff+timedelta(hours=2)).isoformat())["scored_n"], 0)

    def test_result_revision_between_observations_keeps_earlier_fact(self):
        self.publish_result()
        cutoff = self.now.isoformat()
        self.now += timedelta(hours=1)
        self.repo.append("prematch_information_result", self.target["id"], {"fact": self.fact})
        report = self.run_review(as_of=cutoff)
        self.assertEqual(report["scored_n"], 1)
        self.assertEqual(report["records"][0]["label"], 2)
        current = self.run_review()
        self.assertEqual(current["status_counts"], {"scoring_rejected": 1})
        self.assertIn("result_raw_source_missing", current["records"][0]["scoring_error"])

    def test_refresh_advances_clock_only_without_explicit_as_of(self):
        self.now = self.kickoff+timedelta(hours=2)
        cutoff = self.now.isoformat()
        with patch("domain.prematch_information.capture_results",
                   side_effect=lambda *args: self.publish_result()) as capture:
            report = self.run_review(refresh_results=True, as_of=None)
        capture.assert_called_once()
        self.assertEqual(datetime.fromisoformat(report["evaluated_at"]), self.now)
        self.assertEqual(report["scored_n"], 1)
        with patch("domain.prematch_information.capture_results",
                   side_effect=lambda *args: self.publish_result()) as capture:
            report = self.run_review(refresh_results=True, as_of=cutoff)
        capture.assert_called_once()
        self.assertEqual(report["evaluated_at"], cutoff)
        self.assertEqual(report["scored_n"], 0)

    def test_snapshot_and_legacy_rejected_before_result_fetch(self):
        for field in ("snapshot", "decision"):
            damaged = deepcopy(self.record)
            damaged[field]["tampered"] = True
            self.rewrite(damaged)
            with patch.object(scoring, "resolve_result", side_effect=AssertionError("result accessed")):
                self.assertEqual(self.run_review()["eligible"], 0)
        legacy = deepcopy(self.record)
        legacy["schema_version"] = "prematch_decision_v2"
        self.rewrite(legacy)
        self.assertEqual(self.run_review()["eligible"], 0)

    def test_duplicate_target_and_native_alias_are_excluded(self):
        self.rewrite(self.record, "duplicate.json")
        self.assertEqual(self.run_review()["eligible"], 0)
        changed = deepcopy(self.record)
        changed["match"]["match_id"] = "internal_alias"
        changed["decision"]["match"] = deepcopy(changed["match"])
        changed["decision_sha256"] = sha(changed["decision"])
        self.rewrite(changed, "duplicate.json")
        report = self.run_review()
        self.assertEqual(report["eligible"], 0)
        self.assertTrue(all("duplicate_native_target_requires_preregistered_selection" in r["errors"]
                            for r in report["records"]))

    def test_versions_and_windows_have_independent_denominators(self):
        self.publish_result()
        changed = deepcopy(self.record)
        changed["decision"]["decision_code_sha256"]["selection_policy.py"] = "different frozen version"
        changed["decision_sha256"] = sha(changed["decision"])
        self.rewrite(changed, "other_version.json")
        report = self.run_review()
        self.assertEqual(report["scored_n"], 2)
        self.assertEqual(len(report["cohorts"]), 2)
        self.assertTrue(all(c["scored_n"] == 1 for c in report["cohorts"].values()))
        self.assertEqual(self.run_review(protocol_name="actual_T30", minimum_minutes=20,
                                        maximum_minutes=30)["eligible"], 0)

    def test_missing_native_target_is_scoring_rejection_only(self):
        self.rewrite(self.record)
        with patch.object(scoring, "frozen_target", side_effect=ValueError("native_result_binding_missing")):
            report = self.run_review()
        self.assertEqual(report["eligible"], 1)
        self.assertEqual(report["status_counts"], {"scoring_rejected": 1})
        self.assertEqual(report["scored_n"], 0)

    def test_native_input_hash_and_registration_time_must_match(self):
        target = scoring.frozen_target(self.repo, self.record)
        self.assertEqual(target, self.target)
        damaged = deepcopy(self.record)
        damaged["input_binding"]["provenance"]["target"]["away_id"] = "bad"
        with self.assertRaisesRegex(ValueError, "input_conflict"):
            scoring.frozen_target(self.repo, damaged)
        row = self.repo.get_record(self.record["input_binding"]["provenance"]["reference"]["record_id"])
        row["recorded_at"] = self.kickoff.isoformat()
        with patch.object(self.repo, "get_record", return_value=row), self.assertRaises(ValueError):
            scoring.frozen_target(self.repo, self.record)

    def test_malformed_file_is_counted_and_read_only_does_not_persist(self):
        (self.path.parent/"bad.json").write_text("broken")
        self.publish_result()
        report = self.run_review(persist=False)
        self.assertEqual(report["total"], 2)
        self.assertEqual(report["status_counts"], {"rejected": 1, "scored": 1})
        self.assertEqual(self.repo.list_records("prematch_decision_scored"), [])
        self.assertFalse((self.base/".okooo-scraper/runtime/decision_freeze_validation").exists())

    def test_refresh_only_uses_admitted_native_targets(self):
        with patch("domain.prematch_information.capture_results") as capture:
            self.run_review(refresh_results=True)
        self.assertEqual(capture.call_args.args[1], [{"payload": {"target": self.target}}])
        with patch("domain.prematch_information.capture_results", side_effect=ValueError("access blocked")):
            report = self.run_review(refresh_results=True)
        self.assertEqual(report["refresh_error"], "access blocked")
        self.assertEqual(report["scored_n"], 0)

    def test_no_local_result_is_pending_and_protocol_is_validated(self):
        self.now = self.kickoff+timedelta(days=1)
        self.assertEqual(self.run_review()["status_counts"], {"waiting": 1})
        for options in ({"protocol_name": ""}, {"minimum_minutes": 61}, {"maximum_minutes": float("nan")}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.run_review(**options)

    def test_cli_scoring_uses_named_protocol_and_separate_output(self):
        from scripts.audit_decision_freezes import main
        self.publish_result()
        output = self.base/"scored.json"
        argv = ["audit_decision_freezes", "--freeze-dir", str(self.base/FREEZE_DIR),
                "--base-dir", str(self.base), "--protocol-name", "actual_T60",
                "--minimum-minutes", "50", "--maximum-minutes", "60",
                "--score-results", "--output", str(output)]
        with patch("sys.argv", argv):
            self.assertEqual(main(), 0)
        report = json.loads(output.read_text())
        self.assertEqual(report["scored_n"], 1)
        self.assertEqual(report["window_minutes"], [50, 60])
        with patch("sys.argv", [a for a in argv if a != "--score-results"]+["--refresh-results"]), \
                self.assertRaises(SystemExit) as exited:
            main()
        self.assertEqual(exited.exception.code, 2)

    def test_probability_projection_conflict_is_not_scored(self):
        changed = deepcopy(self.record)
        changed["probabilities"] = [.6, .3, .1]
        with self.assertRaisesRegex(ValueError, "projection_conflict"):
            scoring.score_decision(changed, self.fact, self.target,
                                   as_of=(self.kickoff+timedelta(days=1)).isoformat())

    def test_resealed_outer_projections_cannot_override_scoring_inputs(self):
        from domain.freeze_evaluation import evaluate
        for field in ("probabilities", "match", "kickoff", "prediction_status", "prediction_reason",
                      "disposition", "result_type"):
            changed = deepcopy(self.record)
            if field == "probabilities":
                changed["probabilities"] = {"home_win": .6, "draw": .3, "away_win": .1}
                changed["decision"]["probabilities"] = changed["probabilities"]
            elif field == "match":
                changed["match"]["match_id"] = "wrong"
            elif field == "kickoff":
                changed["kickoff"] = (self.kickoff+timedelta(minutes=1)).isoformat()
            elif field in ("prediction_status", "prediction_reason"):
                changed[field] = "changed"
            elif field == "disposition":
                changed["decision"]["disposition"] = "candidate"
            else:
                changed["decision"]["result"] = ["invalid"]
            changed["decision_sha256"] = sha(changed["decision"])
            with self.subTest(field=field):
                result = evaluate(changed, minimum_minutes=50, maximum_minutes=60)
                self.assertFalse(result["eligible"])
                self.assertTrue(result["errors"])


class FreezeSchedulerTest(unittest.TestCase):
    def test_daily_review_includes_ordinary_scoring_with_same_scheduler_protocol(self):
        from scripts.review_prematch_information import main
        from daily_auto_predict import CONFIG
        with TemporaryDirectory() as root, \
                patch("sys.argv", ["review", "--base-dir", root, "--refresh-results",
                                   "--output", root+"/report.json"]), \
                patch("scripts.review_prematch_information.review", return_value={"ok": True}), \
                patch("scripts.review_prematch_information.report", return_value={}), \
                patch.object(scoring, "review", return_value={"scored_n": 1}) as ordinary:
            main()
            data = json.loads((Path(root)/"report.json").read_text())
            self.assertEqual(data["decision_freezes"]["scored_n"], 1)
            self.assertEqual(ordinary.call_args.args, (Path(root),))
            self.assertEqual(ordinary.call_args.kwargs, {
                "protocol_name": "scheduler_prematch_actual_window",
                "minimum_minutes": CONFIG.prematch_min_minutes,
                "maximum_minutes": CONFIG.prematch_max_minutes, "refresh_results": True})
            ordinary.side_effect = ValueError("damaged")
            main()
            data = json.loads((Path(root)/"report.json").read_text())
            self.assertEqual(data["decision_freezes"]["status"], "review_failed")
            self.assertEqual(data["review"], {"ok": True})

    def test_scheduler_reviews_both_ledgers_only_in_independent_worker(self):
        import daily_auto_predict as dap
        with TemporaryDirectory() as root, patch.object(dap, "BASE_DIR", Path(root)), \
                patch.object(dap, "_ensure_logging"), patch.object(dap, "ResultManager"), \
                patch.object(dap, "iter_upcoming_matches", return_value=[]), \
                patch.object(dap, "load_prematch_retries", return_value={}), \
                patch.object(dap, "load_prematch_state", return_value={}), \
                patch.object(dap, "save_prematch_retries"), \
                patch.object(dap, "_webhook_ready", return_value=False), \
                patch.object(dap, "observe_prematch_information"), \
                patch("domain.prematch_increment.review", return_value={}) as shadow, \
                patch.object(scoring, "review", return_value={"total": 0, "eligible": 0,
                    "scored_n": 0, "status_counts": {}}) as ordinary, \
                patch.object(dap, "send_league_card", side_effect=AssertionError("external send")):
            self.assertEqual(dap.run_prematch("unused", dap.CONFIG), 0)
            shadow.assert_not_called()
            ordinary.assert_not_called()
            self.assertEqual(dap.run_prematch_deliveries(""), 0)
            self.assertEqual(shadow.call_count, 1)
            self.assertEqual(ordinary.call_count, 1)
            self.assertTrue(ordinary.call_args.kwargs["refresh_results"])
            self.assertEqual(ordinary.call_args.kwargs["minimum_minutes"], dap.CONFIG.prematch_min_minutes)

    def test_ordinary_review_failure_is_isolated(self):
        import daily_auto_predict as dap
        with patch.object(scoring, "review", side_effect=ValueError("damaged input")):
            self.assertIsNone(dap.review_decision_freezes(dap.CONFIG))


if __name__ == "__main__":
    unittest.main()
