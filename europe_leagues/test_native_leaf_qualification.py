"""原生叶消费必须重读源文与身份；自报verified不能作为成功证据。"""
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import patch

from domain.evidence_dependencies import feature_dependency_gate
from domain.candidate_evaluation import _native_label
from storage.revisions import RevisionRepository
import test_candidate_evaluation as fixtures
from domain.native_qualification import (
    record_native_identity, record_native_leaf, verify_native_leaf,
    verify_native_identity,
)
from test_native_fixture_helpers import native_clock, native_leaf, native_sources
from storage.backup import backup_ledger, restore_ledger, verify_ledger
from domain.candidate_execution import execution_fingerprint
from domain.source_capture import capture_json_response
from test_v2_source_capture import team_html, response


class NativeLeafQualificationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.records = RevisionRepository(self.tmp.name)
        self.clock = datetime.now(timezone.utc) + timedelta(minutes=1)
        self.when = (self.clock - timedelta(minutes=2)).isoformat()

    def leaf(self, **changes):
        return self.records.append("result_evidence", "historical-fixture", {
            "league": "test_league", "verified": True, "match_date": "2020-01-01",
            "event_time": self.when, "first_seen_at": self.when,
            "available_at": self.when, **changes})

    def gate(self, reference):
        return feature_dependency_gate(self.records, reference,
            as_of=self.clock.isoformat(), cutoff_date="2030-01-01")

    def test_verified_result_without_native_source_is_rejected(self):
        gate = self.gate(self.leaf())
        self.assertFalse(gate["passed"], gate)

    def test_raw_uri_and_self_reported_hash_do_not_qualify_result(self):
        gate = self.gate(self.leaf(raw_uri="local-archive", raw_sha256="0" * 64,
                                  actual_winner="draw", actual_score="1-1"))
        self.assertFalse(gate["passed"], gate)

    def test_verified_parent_cannot_launder_unproven_result(self):
        leaf = self.leaf()
        parent = self.records.append("feature_evidence", "future-fixture:home_attack", {
            "league": "test_league", "verified": True, "match_date": "2020-01-01",
            "event_time": self.when, "first_seen_at": self.when,
            "available_at": self.when, "dependencies": [leaf]})
        self.assertFalse(self.gate(parent)["passed"])

    def test_xg_cannot_qualify_from_result_flags_without_native_values(self):
        leaf = self.leaf()
        reference = self.records.append("xg_evidence", "historical-fixture", {
            "league": "test_league", "verified": True, "match_date": "2020-01-01",
            "event_time": self.when, "first_seen_at": self.when,
            "available_at": self.when, "home_xg": 1.2, "away_xg": .7,
            "dependencies": [leaf]})
        self.assertFalse(self.gate(reference)["passed"])


class NativeResultMappingQualificationTest(unittest.TestCase):
    """既有源响应夹具实际入账；自报映射仍不得替代独立跨源证据。"""
    def test_candidate_label_rejects_self_reported_source_identity(self):
        fixture = fixtures.CandidateEvaluationTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        reference = fixture.result(0, unproven=True)
        with self.assertRaisesRegex(ValueError, "mapping|identity"):
            _native_label(fixture.repository, reference, fixture.fixtures["fixture-0"],
                          before=(fixture.start + timedelta(days=2)).isoformat())


class NativeProducerQualificationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.records = RevisionRepository(self.tmp.name)
        self.at = datetime(2035, 10, 2, 12, tzinfo=timezone.utc)
        self.fixture = {"fixture_id": "historical-native", "league": "la_liga",
            "season": "2035-36", "home_team": "A", "away_team": "B",
            "kickoff": "2035-10-01T12:00:00+00:00", "status": "finished"}

    def identity(self, *, kind="result_evidence", **options):
        sofa, under, event, other = native_sources(
            self.records, self.fixture, at=self.at, **options)
        if kind == "xg_evidence":
            sofa, under, event, other = under, sofa, other, event
        with native_clock(self.at):
            return record_native_identity(self.records, self.fixture,
                source_response=sofa, provider_id=event,
                corroborating_source=under, corroborating_event_id=other)

    def test_native_result_and_xg_recompute_from_both_originals(self):
        for kind in ("result_evidence", "xg_evidence"):
            with self.subTest(kind=kind):
                reference = native_leaf(self.records, self.fixture, at=self.at, kind=kind)
                row = self.records.get_record(reference["record_id"])
                checked = verify_native_leaf(self.records, row, as_of=self.at.isoformat(),
                                             cutoff_date="2035-10-02")
                gate = feature_dependency_gate(self.records, reference,
                    as_of=self.at.isoformat(), cutoff_date="2035-10-02")
                self.assertTrue(gate["passed"], gate)
                self.assertEqual(len(checked["bindings"]), 5)
                self.assertEqual(len(gate["bindings"]), 6)
                self.assertEqual(row["recorded_at"], self.at.isoformat())
                self.assertEqual(row["payload"]["available_at"], self.at.isoformat())
                if kind == "result_evidence":
                    self.assertEqual(checked["label"], 0)
                    self.assertEqual(_native_label(self.records, reference, self.fixture,
                                                  before=self.at.isoformat()), 0)
                else:
                    self.assertEqual(row["payload"]["home_xg"], 1.2)

    def test_same_beijing_matchday_is_excluded(self):
        ref = native_leaf(self.records, self.fixture, at=self.at)
        self.assertFalse(feature_dependency_gate(self.records, ref,
            as_of=self.at.isoformat(), cutoff_date="2035-10-01")["passed"])

    def test_wrong_native_competition_season_name_kickoff_and_names_roll_back(self):
        changes = (
            {"tournament": {"uniqueTournament": {"id": 17}}},
            {"season": {"id": 999, "name": "2034/2035"}},
            {"season": {"id": 999, "name": "La Liga 35/36", "year": "34/35"}},
            {"season": {"id": 999, "name": "La Liga 135/36", "year": "35/36"}},
            {"status": {"type": "postponed"}},
            {"startTimestamp": datetime(2035, 10, 1, 13, tzinfo=timezone.utc).timestamp()},
            {"homeTeam": {"id": 1001, "name": "Alias A"}},
            {"homeTeam": {"id": 1002, "name": "B"},
             "awayTeam": {"id": 1001, "name": "A"}},
        )
        for change in changes:
            with self.subTest(change=change):
                before = len(self.records.list_records("fixture_evidence"))
                with self.assertRaises(ValueError):
                    self.identity(sofa_changes=change)
                self.assertEqual(len(self.records.list_records("fixture_evidence")), before)
        self.assertEqual(self.records.list_records("result_evidence"), [])

    def test_typographic_aliases_bind_both_source_ids_and_reject_forged_alias(self):
        self.fixture.update(home_team="Le Havre", away_team="Paris Saint Germain")
        identity = self.identity(sofa_changes={
            "awayTeam": {"id": 1002, "name": "Paris Saint-Germain"},
            "season": {"id": 999, "name": "La Liga 35/36", "year": "35/36"}})
        checked = verify_native_identity(self.records, identity, self.fixture,
                                         before=self.at.isoformat())
        alias = checked["alias_binding"]["teams"]["away"]
        self.assertEqual([row["team_id"] for row in alias["sources"]], ["1002", "22"])
        self.assertEqual(alias["name_key"], "paris saint germain")
        row = self.records.get_record(identity["record_id"])
        with native_clock(self.at):
            forged = self.records.append("fixture_evidence", "forged-alias", {
                **row["payload"], "alias_binding": {"schema": "native_typographic_alias_v1", "teams": {}}})
        with self.assertRaisesRegex(ValueError, "alias_binding"):
            verify_native_identity(self.records, forged, self.fixture,
                                   before=datetime(2040, 1, 1, tzinfo=timezone.utc).isoformat())
        for name in ("PSG", "巴黎圣日耳曼", "Paris St Germain", "Paris Saint Germain Women"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.identity(sofa_changes={"awayTeam": {"id": 1002, "name": name}})

    def test_native_short_name_proves_same_team_without_static_abbreviation(self):
        self.fixture.update(home_team="Paris Saint Germain", away_team="Lyon")
        identity = self.identity(sofa_changes={
            "homeTeam": {"id": 1001, "name": "Paris Saint-Germain", "shortName": "PSG"},
            "awayTeam": {"id": 1002, "name": "Olympique Lyonnais", "shortName": "Lyon"}})
        checked = verify_native_identity(self.records, identity, self.fixture, before=self.at.isoformat())
        binding = checked["alias_binding"]
        self.assertEqual(binding["schema"], "native_source_named_alias_v1")
        sofa = next(row for row in binding["teams"]["away"]["native_name_bindings"]
                    if row["provider"] == "sofascore")
        self.assertEqual(sofa["field"], "shortName")
        self.assertEqual(sofa["value"], "Lyon")
        self.assertEqual(sofa["team_id"], "1002")
        self.assertTrue(sofa["json_pointer"].endswith("/awayTeam/shortName"))

    def test_native_short_name_does_not_resolve_kickoff_or_wrong_side(self):
        self.fixture.update(away_team="Lyon")
        for changes in (
                {"startTimestamp": datetime(2035, 10, 2, 12, tzinfo=timezone.utc).timestamp(),
                 "awayTeam": {"id": 1002, "name": "Olympique Lyonnais", "shortName": "Lyon"}},
                {"homeTeam": {"id": 1001, "name": "A", "shortName": "Lyon"},
                 "awayTeam": {"id": 1002, "name": "Olympique Lyonnais"}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.identity(sofa_changes=changes)
        self.assertEqual(self.records.list_records("fixture_evidence"), [])

    def test_native_short_name_binding_is_recomputed_and_cannot_be_forged(self):
        self.fixture.update(away_team="Lyon")
        identity = self.identity(sofa_changes={
            "awayTeam": {"id": 1002, "name": "Olympique Lyonnais", "shortName": "Lyon"}})
        original = self.records.get_record(identity["record_id"])["payload"]
        with native_clock(self.at):
            forged = self.records.append("fixture_evidence", "forged-native-short-name", {
                **original, "alias_binding": {"schema": "native_source_named_alias_v1", "teams": {}}})
        with self.assertRaisesRegex(ValueError, "alias_binding"):
            verify_native_identity(self.records, forged, self.fixture, before=self.at.isoformat())
        with self.assertRaises(ValueError):
            self.identity(sofa_changes={
                "awayTeam": {"id": 1002, "name": "Olympique Lyonnais", "shortName": "Other Lyon"}})

    def test_history_capture_produces_current_availability_without_backdating(self):
        from scripts.capture_sofascore_fixture_identity import capture_history_case
        from domain.native_source_facts import record_native_source_facts
        fixture = {**self.fixture, "kickoff": "2020-10-01T12:00:00+00:00", "season": "2020-21"}
        started = datetime.now(timezone.utc)
        sofa, under, event, other = native_sources(self.records, fixture, at=started)
        batch = record_native_source_facts(self.tmp.name, sofa)
        with patch("scripts.capture_sofascore_fixture_identity.capture_sofascore_event_page",
                   return_value={"source_response": sofa, "native_batch": batch}):
            report = capture_history_case(self.tmp.name, understat_reference=under,
                understat_event_id=other, source_url="fixture-test", event_id=event)
        self.assertFalse(report["historical_availability_granted"])
        self.assertFalse(report["prediction_created"])
        for ref in report["leaves"].values():
            row = self.records.get_record(ref["record_id"])
            self.assertGreaterEqual(datetime.fromisoformat(row["payload"]["available_at"]), started)
            verify_native_leaf(self.records, row, as_of=datetime.now(timezone.utc).isoformat())
        self.assertEqual(self.records.list_records("model_activation"), [])

    def test_history_capture_keeps_kickoff_conflict_blocked_without_leaves(self):
        from scripts.capture_sofascore_fixture_identity import capture_history_case
        from domain.native_source_facts import record_native_source_facts
        fixture = {**self.fixture, "kickoff": "2020-10-01T12:00:00+00:00", "season": "2020-21"}
        sofa, under, event, other = native_sources(self.records, fixture,
            at=datetime.now(timezone.utc), sofa_changes={
                "startTimestamp": datetime(2020, 10, 2, 12, tzinfo=timezone.utc).timestamp()})
        batch = record_native_source_facts(self.tmp.name, sofa)
        with patch("scripts.capture_sofascore_fixture_identity.capture_sofascore_event_page",
                   return_value={"source_response": sofa, "native_batch": batch}):
            with self.assertRaisesRegex(ValueError, "kickoff_conflict"):
                capture_history_case(self.tmp.name, understat_reference=under,
                    understat_event_id=other, source_url="fixture-test", event_id=event)
        self.assertEqual(self.records.list_records("fixture_evidence"), [])
        self.assertEqual(self.records.list_records("xg_evidence"), [])
        self.assertEqual(self.records.list_records("result_evidence"), [])

    def test_xg_score_disagreement_rolls_back_leaf(self):
        identity = self.identity(kind="xg_evidence", under_changes={"goals": {"h": "2", "a": "0"}})
        with native_clock(self.at), self.assertRaisesRegex(ValueError, "xg_mismatch"):
            record_native_leaf(self.records, identity, kind="xg_evidence")
        self.assertEqual(self.records.list_records("xg_evidence"), [])

    def test_missing_normaltime_rolls_back_result(self):
        identity = self.identity(sofa_changes={"homeScore": {"current": 1}})
        with native_clock(self.at), self.assertRaisesRegex(ValueError, "source_values|90minute"):
            record_native_leaf(self.records, identity, kind="result_evidence")
        self.assertEqual(self.records.list_records("result_evidence"), [])

    def test_forged_label_reference_and_future_clock_fail(self):
        ref = native_leaf(self.records, self.fixture, at=self.at)
        row = self.records.get_record(ref["record_id"])
        altered = {**row, "payload": {**row["payload"], "actual_winner": "away"}}
        with self.assertRaisesRegex(ValueError, "score_mismatch"):
            verify_native_leaf(self.records, altered, as_of=self.at.isoformat())
        forged = {**ref, "payload_hash": "0" * 64}
        self.assertFalse(feature_dependency_gate(self.records, forged,
            as_of=self.at.isoformat(), cutoff_date="2035-10-02")["passed"])
        self.assertFalse(feature_dependency_gate(self.records, ref,
            as_of=(self.at - timedelta(seconds=1)).isoformat(), cutoff_date="2035-10-02")["passed"])
        self.assertEqual(self.records.list_records("model_activation"), [])
        self.assertEqual(self.records.list_records("published_prediction"), [])

    def test_backup_restore_preserves_identity_sources_leaf_and_original_clocks(self):
        refs = [native_leaf(self.records, self.fixture, at=self.at, kind=kind)
                for kind in ("result_evidence", "xg_evidence")]
        with TemporaryDirectory() as directory:
            scratch = Path(directory)
            backup_ledger(self.tmp.name, scratch / "copy.sqlite3")
            restore_ledger(scratch / "copy.sqlite3", scratch / "restored")
            restored = RevisionRepository(scratch / "restored")
            for ref in refs:
                self.assertEqual(self.records.get_record(ref["record_id"]),
                                 restored.get_record(ref["record_id"]))
                self.assertTrue(feature_dependency_gate(restored, ref,
                    as_of=self.at.isoformat(), cutoff_date="2035-10-02")["passed"])
            self.assertEqual(restored.list_records("model_activation"), [])

    def test_backup_rejects_native_identity_with_missing_secondary_source(self):
        identity = self.identity()
        original = self.records.get_record(identity["record_id"])
        self.records.append("fixture_evidence", "broken-native", {
            **original["payload"], "corroborating_source": {
                "record_id": "absent", "payload_hash": "0" * 64}})
        with self.assertRaisesRegex(ValueError, "backup_native"):
            verify_ledger(self.records.path)

    def test_backup_rejects_native_leaf_with_missing_identity(self):
        ref = native_leaf(self.records, self.fixture, at=self.at)
        original = self.records.get_record(ref["record_id"])
        self.records.append("result_evidence", self.fixture["fixture_id"], {
            **original["payload"], "source_identity": {
                "record_id": "absent", "payload_hash": "0" * 64}})
        with self.assertRaisesRegex(ValueError, "backup_native"):
            verify_ledger(self.records.path)

    def test_native_verifier_loaded_binding_is_in_execution_fingerprint(self):
        original = execution_fingerprint()
        with patch("domain.native_qualification.verify_native_leaf",
                   lambda *args, **kwargs: {"label": 0}):
            with self.assertRaises(ValueError):
                execution_fingerprint()
        self.assertEqual(execution_fingerprint(), original)

    def translated_identity(self, *, swapped=False, imported=False):
        sofa, under, event, other = native_sources(self.records, self.fixture, at=self.at)
        chinese = {**self.fixture, "home_team": "甲队", "away_team": "乙队"}
        translations = {}
        with native_clock(self.at):
            for side, team_id, cn, en in (("home", "101", "甲队", "A"), ("away", "102", "乙队", "B")):
                url = "https://pc.dongqiudi.com/team/" + team_id
                _, translations[side] = capture_json_response(
                    response(team_html(team_id, cn, en), url=url), base_dir=self.tmp.name,
                    provider="dongqiudi", source_url=url, entity="team:" + team_id,
                    document_format="dongqiudi_team_html", origin="imported" if imported else "network")
            if swapped:
                translations = {"home": translations["away"], "away": translations["home"]}
            identity = record_native_identity(self.records, chinese, source_response=under,
                provider_id=other, corroborating_source=sofa, corroborating_event_id=event,
                translation_sources=translations)
        return chinese, identity

    def test_chinese_identity_and_leaf_reread_full_closure_and_restore(self):
        chinese, identity = self.translated_identity()
        checked = verify_native_identity(self.records, identity, chinese, before=self.at.isoformat())
        self.assertEqual(len(checked["bindings"]), 9)
        self.assertEqual(checked["alias_binding"]["schema"], "native_evidenced_translation_alias_v1")
        with native_clock(self.at):
            leaf = record_native_leaf(self.records, identity, kind="xg_evidence")
        self.assertTrue(feature_dependency_gate(self.records, leaf, as_of=self.at.isoformat(),
                                               cutoff_date="2035-10-02")["passed"])
        with TemporaryDirectory() as directory:
            backup_ledger(self.tmp.name, Path(directory) / "copy.sqlite3")
            restore_ledger(Path(directory) / "copy.sqlite3", Path(directory) / "restored")
            restored = RevisionRepository(Path(directory) / "restored")
            self.assertTrue(feature_dependency_gate(restored, leaf, as_of=self.at.isoformat(),
                                                   cutoff_date="2035-10-02")["passed"])

    def test_translation_wrong_side_or_imported_observation_rolls_back_identity(self):
        for options in ({"swapped": True}, {"imported": True}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.translated_identity(**options)
        self.assertEqual(self.records.list_records("fixture_evidence"), [])

    def test_translation_static_claim_forged_reference_and_future_time_rejected(self):
        chinese, identity = self.translated_identity()
        original = self.records.get_record(identity["record_id"])["payload"]
        refs = original["translation_sources"]
        for change in (
                {"translation_sources": None},
                {"translation_sources": {**refs, "home": {**refs["home"], "payload_hash": "0" * 64}}},
                {"alias_binding": {"schema": "native_evidenced_translation_alias_v1", "teams": {}}}):
            with native_clock(self.at):
                forged = self.records.append("fixture_evidence", "forged-translation", {**original, **change})
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_native_identity(self.records, forged, chinese, before=self.at.isoformat())
        with self.assertRaises(ValueError):
            verify_native_identity(self.records, identity, chinese,
                                   before=(self.at - timedelta(seconds=1)).isoformat())

    def test_chinese_coverage_counts_reverified_identity_without_feature_or_model_promotion(self):
        from domain.production_feature_coverage import production_feature_coverage
        chinese, identity = self.translated_identity()
        report = production_feature_coverage(self.tmp.name, as_of=self.at.isoformat(), season="2035-36")
        league = report["leagues"]["la_liga"]
        self.assertEqual(league["qualified_chinese_identities"], 1)
        self.assertEqual(league["qualified_xg_leaves"], 0)
        self.assertFalse(league["admission_stages"]["model_activation"]["passed"])
        self.assertFalse(league["production_ready"])


if __name__ == "__main__":
    unittest.main()
