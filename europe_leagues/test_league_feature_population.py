"""联赛分母必须覆盖捕获窗口；全程使用临时双源账本。"""
from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from domain.evidence_dependencies import feature_dependency_gate
from domain.feature_registry import FeatureRegistry, FeatureSpec
from domain.feature_transforms import record_native_feature
from domain.native_qualification import record_native_identity, record_native_leaf
from domain.prediction_evidence import BEIJING
from domain.source_capture import capture_json_response, load_source_response
from storage.revisions import RevisionRepository
from test_native_fixture_helpers import native_clock, native_sources, native_target
from test_v2_source_capture import response, team_html


class LeagueFeaturePopulationTest(unittest.TestCase):
    league = "la_liga"

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repository = RevisionRepository(Path(self.tmp.name))
        self.at = datetime(2030, 1, 3, 11, tzinfo=BEIJING)
        self.fixtures = [
            {"fixture_id": "ab", "league": self.league, "season": "2029-30",
             "home_team": "A", "away_team": "B",
             "kickoff": "2030-01-01T18:00:00+08:00", "status": "finished"},
            {"fixture_id": "cd", "league": self.league, "season": "2029-30",
             "home_team": "C", "away_team": "D",
             "kickoff": "2030-01-02T18:00:00+08:00", "status": "finished"}]
        self.sources, self.dates = [], []
        for index, fixture in enumerate(self.fixtures):
            sofa, under, sofa_id, under_id = native_sources(
                self.repository, fixture, at=self.at - timedelta(seconds=2), event_id=900 + index,
                under_changes={"h": {"id": str(21 + index * 2), "title": fixture["home_team"]},
                               "a": {"id": str(22 + index * 2), "title": fixture["away_team"]},
                               "xG": {"h": str(1.2 + index * 1.2), "a": str(.7 + index)}},
                sofa_changes={"homeTeam": {"id": 1001 + index * 2, "name": fixture["home_team"]},
                              "awayTeam": {"id": 1002 + index * 2, "name": fixture["away_team"]}})
            self.sources.append((sofa, sofa_id, under_id))
            self.dates += json.loads(load_source_response(self.repository, under)[0])["dates"]
        # 历史聚合先于目标比赛快照采集；“最新”不能由同时间的随机 record_id 决定。
        self.population = self.capture(self.dates, at=self.at - timedelta(seconds=1))
        self.dependencies = self.leaves(self.population)
        self.target, self.identity = native_target(self.repository, {
            "fixture_id": "target", "league": self.league, "season": "2029-30",
            "home_team": "A", "away_team": "B",
            "kickoff": "2030-01-03T18:00:00+08:00", "status": "scheduled"}, at=self.at)

    def capture(self, dates, *, at=None, competition=None):
        from domain.native_qualification import COMPETITIONS
        competition = competition or COMPETITIONS[self.league][0]
        url = "https://understat.com/getLeagueData/" + competition + "/2029"
        with native_clock(at or self.at):
            return capture_json_response(response(json.dumps({"dates": dates}).encode(), url=url),
                base_dir=self.repository.path.parents[2], provider="understat",
                source_url=url, entity=competition + ":2029")[1]

    def leaves(self, population):
        refs = []
        for fixture, (sofa, sofa_id, under_id) in zip(self.fixtures, self.sources):
            with native_clock(self.at):
                mapping = record_native_identity(self.repository, fixture,
                    source_response=population, provider_id=under_id,
                    corroborating_source=sofa, corroborating_event_id=sofa_id)
                refs.append(record_native_leaf(self.repository, mapping, kind="xg_evidence"))
        return refs

    def produce(self, name="home_attack", *, dependencies=None, population=None):
        with native_clock(self.at):
            return record_native_feature(self.repository, feature_name=name,
                target_fixture=self.target, target_identity=self.identity,
                dependencies=self.dependencies if dependencies is None else dependencies,
                population_source=self.population if population is None else population,
                window_start="2029-12-01", provider_version="schema-1")

    def gate(self, ref):
        return feature_dependency_gate(self.repository, ref,
            as_of=self.at.isoformat(), cutoff_date="2030-01-03")

    def test_four_rates_use_all_league_matches_and_registry(self):
        for name, expected in (("home_attack", .8), ("home_defense", .7 / 1.5),
                               ("away_attack", .7 / 1.5), ("away_defense", .8)):
            with self.subTest(name=name):
                ref = self.produce(name)
                body = self.repository.get(ref["record_id"])
                self.assertAlmostEqual(body["value"], expected)
                self.assertEqual(body["receipt"]["sample_count"], 2)
                self.assertEqual(body["receipt"]["team_sample_count"], 1)
                self.assertEqual(body["receipt"]["population_scope"], "complete_captured_understat_window")
                self.assertTrue(self.gate(ref)["passed"])
                spec = FeatureSpec(name, "relative_rate", "native_league_xg_rate_v1",
                                   "native_league_history")
                snapshot = FeatureRegistry([spec]).snapshot({name: body["value"]}, {name: ref},
                    as_of=self.at.isoformat(), cutoff_date="2030-01-03", provider_version="schema-1",
                    repository=self.repository, fixture_id="target")
                self.assertTrue(snapshot["passed"], snapshot)

    def native_strengths(self, **overrides):
        from domain.feature_registry import resolve_native_strengths
        request = dict(fixture_id="target", fixture_record_id=self.target["record_id"],
                       league=self.league, as_of=self.at.isoformat(),
                       cutoff_date="2030-01-03", provider_version="schema-1")
        request.update(overrides)
        return resolve_native_strengths(self.repository, **request)

    def test_native_strength_resolver_reads_all_four_without_caller_values(self):
        for name in ("home_attack", "home_defense", "away_attack", "away_defense"):
            self.produce(name)
        resolved = self.native_strengths()
        self.assertTrue(resolved["passed"], resolved["errors"])
        self.assertAlmostEqual(resolved["values"]["home_attack"], .8)
        self.assertFalse(self.native_strengths(fixture_record_id="wrong-version")["passed"])
        self.assertFalse(self.native_strengths(provider_version="wrong-schema")["passed"])

    def test_native_strength_partial_and_forged_values_do_not_replace_any_side(self):
        for name in ("home_attack", "home_defense", "away_attack"):
            self.produce(name)
        self.assertEqual(self.native_strengths()["values"], {})
        ref = self.produce("away_defense")
        body = deepcopy(self.repository.get(ref["record_id"]))
        body["value"] = 987.0
        with native_clock(self.at):
            bad = self.repository.append("feature_evidence", "target:away_defense", body)
        self.assertFalse(self.native_strengths(evidence={"away_defense": bad})["passed"])
        self.assertEqual(self.native_strengths()["values"], {})

    def test_native_strengths_reach_actual_team_preparation(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from domain.inference_preparation import MatchStageInputs, prepare_teams
        for name in ("home_attack", "home_defense", "away_attack", "away_defense"):
            self.produce(name)
        service = SimpleNamespace(
            base_dir=self.repository.path.parents[2],
            apply_dynamic_weights=Mock(return_value={}),
            _resolve_league_strategy_policy=Mock(return_value={}),
            team_manager=SimpleNamespace(analyze_team_strength=Mock(
                side_effect=lambda *args, **kwargs: {
                    "attack": 9.0, "defense": 8.0, "strength": 75})),
            market_policy_resolver=SimpleNamespace(apply_match_context=Mock(return_value={})),
            match_intelligence_engine=SimpleNamespace(_build_match_intelligence=Mock(return_value={})),
            league_config={self.league: {"avg_goals": 2.6}})
        context = {"native_strength_target": {
            "fixture_id": "target", "fixture_record_id": self.target["record_id"]},
            "run_as_of": self.at.isoformat(), "model_manifest": {"input_schema": "schema-1"}}
        inputs = MatchStageInputs("A", "B", self.league, "2030-01-03", {},
                                  context, {"context_applied": {}})
        teams = prepare_teams(service, inputs)
        self.assertTrue(context["native_strength_consumption_gate"]["passed"])
        self.assertAlmostEqual(teams.home_strength["attack"], .8)
        self.assertAlmostEqual(teams.away_strength["defense"], .8)
        passed_strength = service.market_policy_resolver.apply_match_context.call_args.kwargs
        self.assertAlmostEqual(passed_strength["home_strength"]["defense"], .7 / 1.5)

    def test_subset_duplicate_and_empty_population_queue_rollback(self):
        for deps in (self.dependencies[:1], self.dependencies + self.dependencies[:1], []):
            with self.subTest(deps=len(deps)):
                before = self.repository.list_records("feature_evidence")
                with self.assertRaises(ValueError):
                    self.produce(dependencies=deps)
                self.assertEqual(before, self.repository.list_records("feature_evidence"))

    def test_missing_population_reference_rolls_back(self):
        with self.assertRaises(ValueError):
            self.produce(population={})
        self.assertEqual(self.repository.list_records("feature_evidence"), [])

    def test_equal_but_different_source_cannot_replace_frozen_population(self):
        with self.assertRaises(ValueError):
            self.produce(population=self.capture(self.dates))
        self.assertEqual(self.repository.list_records("feature_evidence"), [])

    def test_extra_finished_row_requires_corresponding_native_leaf(self):
        dates = deepcopy(self.dates)
        dates.append({**dates[-1], "id": "2000"})
        population = self.capture(dates)
        deps = self.leaves(population)
        with self.assertRaises(ValueError):
            self.produce(dependencies=deps, population=population)
        self.assertEqual(self.repository.list_records("feature_evidence"), [])

    def test_invalid_source_row_cannot_disappear_from_denominator(self):
        population = self.capture(self.dates + [{"id": "2000"}])
        with self.assertRaises(ValueError):
            self.produce(population=population)
        self.assertEqual(self.repository.list_records("feature_evidence"), [])

    def test_future_source_capture_is_not_available_to_parent(self):
        future = self.capture(self.dates, at=datetime(2030, 1, 3, 12, tzinfo=BEIJING))
        with self.assertRaises(ValueError):
            self.produce(population=future)

    def test_changed_denominator_or_population_is_rejected_on_read(self):
        ref = self.produce()
        body = self.repository.get(ref["record_id"])
        for changes in ({"value": 99}, {"population_source": {}},
                        {"receipt": {**body["receipt"], "league_xg_per_team_match": 99}}):
            with native_clock(self.at):
                other = self.repository.append("feature_evidence", "target:home_attack",
                                               {**body, **changes})
            self.assertFalse(self.gate(other)["passed"], changes)

    def test_zero_denominator_is_blocked(self):
        dates = deepcopy(self.dates)
        for row in dates:
            row["xG"] = {"h": "0", "a": "0"}
        population = self.capture(dates)
        deps = self.leaves(population)
        with self.assertRaises(ValueError):
            self.produce(dependencies=deps, population=population)
        self.assertEqual(self.repository.list_records("feature_evidence"), [])

    def test_backup_preserves_population_source_and_rejects_missing_binding(self):
        from storage.backup import backup_ledger, restore_ledger, verify_ledger
        ref = self.produce()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = backup_ledger(self.repository.path.parents[2], root / "backup.sqlite3")
            restore_ledger(root / "backup.sqlite3", root / "restored")
            copy = RevisionRepository(root / "restored")
            self.assertEqual(copy.get(ref["record_id"]), self.repository.get(ref["record_id"]))
            self.assertTrue(feature_dependency_gate(copy, ref, as_of=self.at.isoformat(),
                                                    cutoff_date="2030-01-03")["passed"])
            self.assertFalse(result["native_preservation"]["model_qualification_authorized"])
        body = self.repository.get(ref["record_id"])
        with native_clock(self.at):
            self.repository.append("feature_evidence", "target:home_attack",
                                   {**body, "population_source": {}})
        with self.assertRaises(ValueError):
            verify_ledger(self.repository.path)

    def test_five_leagues_keep_independent_denominators(self):
        from domain.native_qualification import COMPETITIONS
        for league in COMPETITIONS:
            with self.subTest(league=league):
                case = LeagueFeaturePopulationTest()
                case.league = league
                try:
                    case.setUp()
                    ref = case.produce()
                    self.assertAlmostEqual(case.repository.get(ref["record_id"])["value"], .8)
                    self.assertTrue(case.gate(ref)["passed"])
                finally:
                    case.doCleanups()

    def test_target_name_cannot_reuse_different_native_team_id(self):
        fixture = self.repository.get(self.target["record_id"])
        fixture = {key: fixture[key] for key in (
            "fixture_id", "league", "season", "home_team", "away_team", "kickoff", "status")}
        sofa, under, sofa_id, under_id = native_sources(self.repository, fixture, at=self.at,
            event_id=800, sofa_changes={"status": {"type": "notstarted"},
                                      "homeTeam": {"id": 9999, "name": "A"}},
            under_changes={"isResult": False, "h": {"id": "999", "title": "A"}})
        from storage.fixtures import FixtureRepository
        with native_clock(self.at):
            self.identity = record_native_identity(self.repository, fixture,
                source_response=sofa, provider_id=sofa_id,
                corroborating_source=under, corroborating_event_id=under_id)
            self.target = FixtureRepository(self.repository.path.parents[2]).revise(
                fixture, provider="sofascore", provider_id=sofa_id, evidence_id=self.identity["record_id"],
                now=self.at.isoformat(), key=fixture["fixture_id"] + ":id-change")
        with self.assertRaisesRegex(ValueError, "target_team_identity_conflict"):
            self.produce()
        self.assertEqual(self.repository.list_records("feature_evidence"), [])

    def test_renamed_target_preserves_native_team_population_and_denominator(self):
        fixture = {key: self.repository.get(self.target["record_id"])[key] for key in (
            "fixture_id", "league", "season", "home_team", "away_team", "kickoff", "status")}
        fixture.update(fixture_id="renamed-target", home_team="Official A", away_team="Official B")
        self.target, self.identity = native_target(self.repository, fixture, at=self.at, event_id=810)
        ref = self.produce()
        body = self.repository.get(ref["record_id"])
        self.assertAlmostEqual(body["value"], .8)
        self.assertEqual(body["receipt"]["team_sample_count"], 1)
        self.assertEqual(body["receipt"]["sample_count"], 2)
        self.assertEqual(body["receipt"]["league_xg_per_team_match"], 1.5)
        self.assertTrue(self.gate(ref)["passed"])

    def test_chinese_target_uses_both_native_ids_for_english_history_and_backup_closure(self):
        from storage.fixtures import FixtureRepository
        from storage.backup import backup_ledger, restore_ledger
        fixture = self.repository.get(self.target["record_id"])
        fixture = {key: fixture[key] for key in (
            "fixture_id", "league", "season", "home_team", "away_team", "kickoff", "status")}
        fixture.update(home_team="甲队", away_team="乙队")
        mapping = self.repository.get(self.identity["record_id"])
        translations = {}
        with native_clock(self.at):
            for side, team_id, cn, en in (("home", "101", "甲队", "A"), ("away", "102", "乙队", "B")):
                url = "https://pc.dongqiudi.com/team/" + team_id
                _, translations[side] = capture_json_response(
                    response(team_html(team_id, cn, en), url=url),
                    base_dir=self.repository.path.parents[2], provider="dongqiudi",
                    source_url=url, entity="team:" + team_id, document_format="dongqiudi_team_html")
            self.identity = record_native_identity(self.repository, fixture,
                source_response=mapping["source_response"], provider_id=mapping["provider_id"],
                corroborating_source=mapping["corroborating_source"],
                corroborating_event_id=mapping["corroborating_event_id"], translation_sources=translations)
            self.target = FixtureRepository(self.repository.path.parents[2]).revise(
                fixture, provider=mapping["provider"], provider_id=mapping["provider_id"],
                evidence_id=self.identity["record_id"], now=self.at.isoformat(), key="chinese-target")
        refs = [self.produce(name) for name in ("home_attack", "home_defense", "away_attack", "away_defense")]
        with native_clock(self.at):
            refs.append(record_native_feature(self.repository, feature_name="home_xg_for_mean",
                target_fixture=self.target, target_identity=self.identity,
                dependencies=[self.dependencies[0]], window_start="2029-12-01", provider_version="schema-1"))
        self.assertAlmostEqual(self.repository.get(refs[0]["record_id"])["value"], .8)
        self.assertAlmostEqual(self.repository.get(refs[-1]["record_id"])["value"], 1.2)
        for ref in refs:
            self.assertTrue(self.gate(ref)["passed"])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            backup_ledger(self.repository.path.parents[2], root / "backup.sqlite3")
            restore_ledger(root / "backup.sqlite3", root / "restored")
            copy = RevisionRepository(root / "restored")
            for ref in refs:
                self.assertTrue(feature_dependency_gate(copy, ref, as_of=self.at.isoformat(),
                                                        cutoff_date="2030-01-03")["passed"])

    def test_window_uses_beijing_day_and_excludes_same_day(self):
        population = self.capture(self.dates + [{
            **self.dates[-1], "id": "2000", "datetime": "2030-01-02 16:01:00"}])
        deps = self.leaves(population)
        ref = self.produce(dependencies=deps, population=population)
        self.assertEqual(self.repository.get(ref["record_id"])["receipt"]["sample_count"], 2)
        self.assertTrue(self.gate(ref)["passed"])

    def test_coverage_recomputes_rates_and_keeps_observations_separate(self):
        from domain.production_feature_coverage import production_feature_coverage
        ref = self.produce()
        before = self.repository._read_rows("SELECT count(*) FROM revisions")[0][0]
        report = production_feature_coverage(self.repository.path.parents[2],
                                            as_of=self.at.isoformat(), season="2029-30")
        item = report["leagues"][self.league]
        self.assertEqual(item["observed_native_fixtures"], 1)  # Latest target source, not a fallback.
        self.assertEqual(item["qualified_xg_leaves"], 2)
        self.assertEqual(item["qualified_relative_rates"]["home_attack"], 1)
        self.assertFalse(item["production_ready"])
        self.assertEqual(report["ledger_writes"], 0)
        self.assertEqual(before, self.repository._read_rows("SELECT count(*) FROM revisions")[0][0])
        self.assertIsNotNone(ref)

    def test_coverage_handles_forbidden_and_invalid_json_without_retry(self):
        from domain.production_feature_coverage import production_feature_coverage
        import requests
        url = "https://api.sofascore.com/api/v1/event/900"
        with native_clock(self.at):
            with self.assertRaises(requests.HTTPError):
                capture_json_response(response(b"Forbidden", url=url, status=403),
                    base_dir=self.repository.path.parents[2], provider="sofascore",
                    source_url=url, entity="900")
        report = production_feature_coverage(self.repository.path.parents[2],
                                            as_of=self.at.isoformat(), season="2029-30")
        self.assertEqual(len(report["source_failures"]), 1)
        self.assertEqual(report["source_failures"][0]["failure_class"], "access_forbidden")
        self.assertFalse(report["source_failures"][0]["retry_automatically"])
        self.assertEqual(report["network_requests"], 0)

    def test_coverage_before_capture_has_no_visible_evidence(self):
        from domain.production_feature_coverage import production_feature_coverage
        report = production_feature_coverage(self.repository.path.parents[2],
            as_of="2025-01-01T00:00:00+08:00", season="2029-30")
        self.assertEqual(report["record_counts"], {})
        self.assertEqual(report["leagues"][self.league]["qualified_xg_leaves"], 0)

    def test_coverage_missing_ledger_does_not_create_files(self):
        from domain.production_feature_coverage import production_feature_coverage
        with TemporaryDirectory() as tmp:
            report = production_feature_coverage(Path(tmp), as_of=self.at.isoformat(), season="2029-30")
            self.assertEqual(report["status"], "NO_LEDGER")
            self.assertEqual(list(Path(tmp).iterdir()), [])
