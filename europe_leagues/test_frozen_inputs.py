"""冻结故障注入：使用真实临时文件，不替换待验证读取器。"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from domain.evidence_records import freeze_run_inputs, verify_run_inputs
from domain.inference import InferencePipelineService
from domain.league_model_profile import LeagueModelProfileResolver
from domain.team_strength import TeamStrengthService
from domain.xg_data import matchup_xg
from storage.frozen_inputs import (
    SnapshotInputError, bind_snapshot, isolated_run, open as frozen_open,
    release_snapshot, snapshot_state,
    manage_run_context, observe_reads, observed_reads, read_text,
)
from storage.ratings import RatingService


class FrozenInputsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(release_snapshot)
        self.root = Path(self.tmp.name)
        (self.root / "test_league").mkdir()
        self.path = self.root / "test_league/team_xg_understat.json"
        self.path.write_text(json.dumps({"teams": {"A": {"matches": [
            {"date": "2026-01-01", "xg_for": 1, "xga": 2}]}}}))

    def freeze(self):
        return freeze_run_inputs(self.root, league="test_league",
                                 match_date="2030-01-01", current_odds={},
                                 analysis_context={})

    def test_run_snapshot_keeps_original_bytes_and_reports_mutation(self):
        frozen = self.freeze()
        original = self.path.read_text()
        bind_snapshot(frozen)
        self.path.write_text("late replacement")
        with frozen_open(self.path) as stream:
            self.assertEqual(stream.read(), original)
        self.assertFalse(verify_run_inputs(frozen)["passed"])

    def test_unfrozen_read_and_write_fail_and_leave_gap(self):
        bind_snapshot(self.freeze())
        for path, mode in ((self.root / "new.json", "r"), (self.path, "w")):
            with self.assertRaises(SnapshotInputError):
                frozen_open(path, mode)
        self.assertEqual(len(snapshot_state()["gaps"]), 2)

    def test_isolated_run_restores_parent_on_exception(self):
        frozen = self.freeze()
        bind_snapshot(frozen)
        parent = snapshot_state()

        @isolated_run
        def fail():
            self.assertIsNone(snapshot_state())
            bind_snapshot(frozen)
            raise RuntimeError("injected")

        with self.assertRaisesRegex(RuntimeError, "injected"):
            fail()
        self.assertIs(snapshot_state(), parent)

    def test_deferred_read_scope_closes_on_exception_and_restores_parent(self):
        with observe_reads() as parent:
            @isolated_run
            def fail():
                # 前置准备写入完成后才开启只读消费阶段。
                with frozen_open(self.path, "a") as stream:
                    stream.write("\n")
                child, finish = manage_run_context(observe_reads())
                read_text(self.path)
                self.assertIn(str(self.path.resolve()), child["files"])
                raise RuntimeError("stage interrupted")
            with self.assertRaisesRegex(RuntimeError, "stage interrupted"):
                fail()
            self.assertIs(observed_reads(), parent)
            self.assertEqual(parent["files"], {})
        self.assertIsNone(observed_reads())

    def test_deferred_workflow_restores_profiler_when_stage_raises(self):
        import sys
        import warnings
        from domain.inference_consumption import observe_workflow_consumption
        previous = sys.getprofile()
        @isolated_run
        def fail():
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                observation, finish = manage_run_context(observe_workflow_consumption())
            read_text(self.path)
            raise RuntimeError("risk stage interrupted")
        with self.assertRaisesRegex(RuntimeError, "risk stage interrupted"):
            fail()
        self.assertIs(sys.getprofile(), previous)
        self.assertIsNone(observed_reads())

    def test_closed_deferred_scope_is_idempotent_and_no_longer_restricts_writes(self):
        @isolated_run
        def run():
            child, finish = manage_run_context(observe_reads())
            read_text(self.path)
            finish()
            finish()
            self.assertIsNone(observed_reads())
            with frozen_open(self.path, "a") as stream:
                stream.write("\n")
            return child
        self.assertIn(str(self.path.resolve()), run()["files"])

    def test_deferred_scope_requires_an_isolated_run_owner(self):
        with self.assertRaisesRegex(RuntimeError, "isolated_run_required"):
            manage_run_context(observe_reads())

    def test_threads_do_not_inherit_other_run_snapshot(self):
        bind_snapshot(self.freeze())
        with ThreadPoolExecutor(max_workers=1) as pool:
            self.assertIsNone(pool.submit(snapshot_state).result())
        self.assertIsNotNone(snapshot_state())

    def test_xg_preloaded_cache_cannot_override_run_snapshot(self):
        service = InferencePipelineService.__new__(InferencePipelineService)
        service.base_dir = self.root
        service._XG_TEAM_ALIASES = {}
        service._team_xg_cache = {"test_league": {"A": [{"xg_for": 99}]}}
        bind_snapshot(self.freeze())
        data = service._load_team_xg("test_league")
        self.assertEqual(data["A"][0]["xg_for"], 1)

    def test_rating_preloaded_cache_cannot_override_run_snapshot(self):
        path = self.root / ".okooo-scraper/runtime/elo_ratings.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"test_league": {"A": {"elo": 1501, "games": 5}}}))
        service = RatingService(str(self.root))
        service._data()
        service._cache = {"test_league": {"A": {"elo": 9999}}}
        bind_snapshot(self.freeze())
        self.assertEqual(service.get_ratings("test_league", "A")["elo"], 1501)

    def test_profile_preloaded_memory_cannot_override_frozen_config(self):
        path = self.root / "config/league_model_profiles.json"
        path.parent.mkdir()
        path.write_text(json.dumps({"test_league": {"xg_strength_weight": .25}}))
        resolver = LeagueModelProfileResolver(str(self.root))
        resolver.config["test_league"]["xg_strength_weight"] = .99
        bind_snapshot(self.freeze())
        path.unlink()
        self.assertEqual(resolver.resolve("test_league")["xg_strength_weight"], .25)

    def test_strength_xg_memory_cannot_override_frozen_file(self):
        service = TeamStrengthService(str(self.root))
        service._team_xg["test_league"] = {"teams": {"A": {"n": 99}}}
        bind_snapshot(self.freeze())
        self.path.unlink()
        self.assertEqual(service._load_league_team_xg("test_league")["teams"]["A"]["matches"][0]["xg_for"], 1)

    def test_frozen_xg_cannot_consume_unbound_retrospective_values(self):
        raw = {"teams": {team: {"matches": [
            {"date": "2026-01-01", "xg_for": 1.2, "xga": .8},
            {"date": "2026-01-02", "xg_for": 1.1, "xga": 1.3},
            {"date": "2026-01-03", "xg_for": 1.5, "xga": .7}]} for team in ("A", "B")}}
        self.assertIsNotNone(matchup_xg(raw, "A", "B", "2030-01-01")[0])
        bind_snapshot(self.freeze())
        self.assertIsNone(matchup_xg(raw, "A", "B", "2030-01-01")[0])

    def test_strength_records_exact_parameters_and_actual_read_hashes(self):
        service = TeamStrengthService(str(self.root))
        result = service.analyze_team_strength("test_league", "A", match_date="2030-01-01",
                                               xg_blend_weight_override=.25,
                                               okooo_squad_value_wan=123)
        provenance = result["feature_provenance"]
        self.assertFalse(provenance["all_inputs_bound"])
        self.assertEqual(provenance["parameters"]["okooo_squad_value_wan"], 123)
        self.assertIn(str(self.path.resolve()), provenance["file_inputs"])

    def test_nested_observation_preserves_strength_reads_for_outer_run(self):
        from storage.frozen_inputs import observe_reads
        service = TeamStrengthService(str(self.root))
        with observe_reads() as outer:
            strength = service.analyze_team_strength("test_league", "A", match_date="2030-01-01",
                                                    xg_blend_weight_override=.25)
        self.assertIn(str(self.path.resolve()), outer["files"])
        self.assertEqual(outer["files"][str(self.path.resolve())]["sha256"],
                         strength["feature_provenance"]["file_inputs"][str(self.path.resolve())]["sha256"])

    def test_nested_observation_propagates_read_changes_and_rejected_writes(self):
        from storage.frozen_inputs import observe_reads, read_text
        with observe_reads() as outer:
            read_text(self.path)
            self.path.write_text("replacement")
            with observe_reads():
                read_text(self.path)
                with self.assertRaises(SnapshotInputError):
                    frozen_open(self.path, "w")
        self.assertIn("input_changed_during_transform", outer["gaps"])
        self.assertIn("write_during_transform", outer["gaps"])


if __name__ == "__main__":
    unittest.main()
