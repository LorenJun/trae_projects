"""Loop-Engineering 编排层单元测试。

覆盖：阶段编排（SYNC/REVIEW/GATE）、收敛/漂移判定、multiplier delta 计算、
LoopReport 落盘与滚动清理、以及阶段失败时的隔离与 health 降级。
所有测试注入 fake 的 sync_fn/review_fn，不触碰真实数据源与网络。
"""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from harness.loop import LoopController, build_loop_pipeline


def _fake_review_payload(by_league):
    """构造与 PredictionReviewLearningService.build_summary 同构的最小复盘 summary。"""
    learning_by_league = {}
    overview = {}
    for code, spec in by_league.items():
        learning_by_league[code] = {
            "reviewed_sample_count": spec["samples"],
            "learning_multipliers": {
                "draw_multiplier": spec["draw"],
                "upset_multiplier": spec["upset"],
            },
        }
        overview[code] = {"completed_count": spec["samples"]}
    return {
        "updated_at": datetime.now().isoformat(),
        "completed_sample_count": sum(s["samples"] for s in by_league.values()),
        "reviewed_sample_count": min(12, sum(s["samples"] for s in by_league.values())),
        "learning_context": {"by_league": learning_by_league},
        "league_overview": overview,
        # 大小球「零弃权」审计：默认给一个满覆盖口径，便于断言 REVIEW 阶段透出。
        "over_under_review": {
            "sample_count": 12,
            "with_actual_count": 12,
            "abstained_count": 0,
            "coverage_rate": 1.0,
        },
    }


class LoopControllerTest(unittest.TestCase):
    def _controller(self, temp_dir, *, sync=None, review=None, policy=None, clock=None):
        sync = sync or {"updated_count": 3, "due_count": 4, "pending_count": 1}
        review = review or _fake_review_payload(
            {"la_liga": {"samples": 10, "draw": 1.0, "upset": 1.0}}
        )
        return LoopController(
            temp_dir,
            policy=policy or {},
            sync_fn=lambda base_dir, *, now, limit: dict(sync),
            review_fn=lambda base_dir, *, days, sample_limit: dict(review),
            clock=clock or (lambda: datetime(2026, 8, 18, 20, 0, 0)),
        )

    def test_run_cycle_emits_report_with_all_stages(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            controller = self._controller(temp_dir)
            report = controller.run_cycle(predict_stats={"predicted": 6})

            self.assertEqual(report["cycle_id"], "20260818-200000")
            self.assertEqual(set(report["stages"].keys()), {"sync", "review", "gate", "predict"})
            self.assertEqual(report["stages"]["sync"]["backfilled"], 3)
            self.assertEqual(report["stages"]["predict"]["predicted"], 6)
            self.assertTrue(report["stages"]["predict"]["recorded"])
            self.assertEqual(report["health"]["loop_status"], "healthy")

    def test_report_is_written_to_disk(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            controller = self._controller(temp_dir)
            controller.run_cycle()

            report_file = controller.report_dir() / "20260818-200000.json"
            self.assertTrue(report_file.exists())
            payload = json.loads(report_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["cycle_id"], "20260818-200000")

    def test_review_stage_surfaces_over_under_zero_abstention_coverage(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            controller = self._controller(temp_dir)
            report = controller.run_cycle()
            coverage = report["stages"]["review"]["over_under_coverage"]
            self.assertEqual(coverage["with_actual_count"], 12)
            self.assertEqual(coverage["abstained_count"], 0)
            self.assertEqual(coverage["coverage_rate"], 1.0)
            self.assertTrue(coverage["zero_abstention"])

    def test_review_stage_flags_non_zero_abstention(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            review = _fake_review_payload({"la_liga": {"samples": 10, "draw": 1.0, "upset": 1.0}})
            # 归档缺真实盘口导致的合理弃权：coverage 应<1，zero_abstention=False。
            review["over_under_review"] = {
                "sample_count": 8,
                "with_actual_count": 10,
                "abstained_count": 2,
                "coverage_rate": 0.8,
            }
            controller = self._controller(temp_dir, review=review)
            report = controller.run_cycle()
            coverage = report["stages"]["review"]["over_under_coverage"]
            self.assertEqual(coverage["abstained_count"], 2)
            self.assertEqual(coverage["coverage_rate"], 0.8)
            self.assertFalse(coverage["zero_abstention"])

    def test_coverage_computed_from_due_and_pending(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            controller = self._controller(
                temp_dir, sync={"updated_count": 3, "due_count": 4, "pending_count": 1}
            )
            report = controller.run_cycle()
            # coverage = (due - pending) / due = (4 - 1) / 4 = 0.75
            self.assertEqual(report["stages"]["gate"]["coverage"], 0.75)
            self.assertTrue(report["stages"]["gate"]["coverage_ok"])

    def test_coverage_defaults_to_full_when_no_due_entries(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            controller = self._controller(
                temp_dir, sync={"updated_count": 0, "due_count": 0, "pending_count": 0}
            )
            report = controller.run_cycle()
            self.assertEqual(report["stages"]["gate"]["coverage"], 1.0)

    def test_insufficient_sample_league_not_marked_converged(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            review = _fake_review_payload(
                {
                    "la_liga": {"samples": 10, "draw": 1.0, "upset": 1.0},
                    "ligue_1": {"samples": 3, "draw": 1.0, "upset": 1.0},
                }
            )
            controller = self._controller(temp_dir, review=review)
            report = controller.run_cycle()
            gate = report["stages"]["gate"]
            self.assertIn("ligue_1", gate["insufficient_sample_leagues"])
            self.assertNotIn("ligue_1", gate["converged_leagues"])
            # 样本充足且相对上轮（无上轮=对比默认 1.0）零变化 -> 判定已收敛
            self.assertIn("la_liga", gate["converged_leagues"])

    def test_multiplier_delta_and_drift_against_previous_cycle(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            # 第一轮：la_liga draw=1.0
            controller1 = self._controller(
                temp_dir,
                review=_fake_review_payload({"la_liga": {"samples": 10, "draw": 1.0, "upset": 1.0}}),
                clock=lambda: datetime(2026, 8, 17, 20, 0, 0),
            )
            controller1.run_cycle(cycle_id="20260817-nightly")

            # 第二轮：la_liga draw=1.08（相对上轮 +0.08，超过默认 step_cap 0.05）
            controller2 = self._controller(
                temp_dir,
                review=_fake_review_payload({"la_liga": {"samples": 10, "draw": 1.08, "upset": 1.0}}),
                clock=lambda: datetime(2026, 8, 18, 20, 0, 0),
            )
            report = controller2.run_cycle(cycle_id="20260818-nightly")

            delta = report["multiplier_deltas"]["la_liga"]
            self.assertAlmostEqual(delta["draw"], 0.08, places=4)
            self.assertTrue(delta["capped"])
            self.assertIn("la_liga", report["stages"]["gate"]["capped_leagues"])
            self.assertAlmostEqual(report["health"]["drift_score"], 0.08, places=4)

    def test_enforce_false_never_freezes_or_breaks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            # 覆盖率很低 + 大漂移，但 enforce 默认 false，不应真正冻结/熔断
            controller1 = self._controller(
                temp_dir,
                review=_fake_review_payload({"ligue_1": {"samples": 3, "draw": 1.0, "upset": 1.0}}),
                clock=lambda: datetime(2026, 8, 17, 20, 0, 0),
            )
            controller1.run_cycle(cycle_id="20260817-nightly")
            controller2 = self._controller(
                temp_dir,
                sync={"updated_count": 0, "due_count": 5, "pending_count": 5},
                review=_fake_review_payload({"ligue_1": {"samples": 3, "draw": 1.5, "upset": 1.0}}),
                clock=lambda: datetime(2026, 8, 18, 20, 0, 0),
            )
            report = controller2.run_cycle(cycle_id="20260818-nightly")
            gate = report["stages"]["gate"]
            self.assertFalse(gate["enforce"])
            self.assertEqual(gate["frozen_leagues"], [])
            self.assertEqual(gate["circuit_broken_leagues"], [])
            # 但候选清单仍应记录，供 Phase 3 启用护栏时参考
            self.assertIn("ligue_1", gate["would_freeze_leagues"])
            self.assertIn("ligue_1", gate["would_circuit_break_leagues"])

    def test_enforce_true_freezes_and_breaks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            policy = {"safety_gates": {"enforce": True, "freeze_if_coverage_below": 0.6, "circuit_break_drift_above": 0.15}}
            controller1 = self._controller(
                temp_dir,
                review=_fake_review_payload({"ligue_1": {"samples": 3, "draw": 1.0, "upset": 1.0}}),
                policy=policy,
                clock=lambda: datetime(2026, 8, 17, 20, 0, 0),
            )
            controller1.run_cycle(cycle_id="20260817-nightly")
            controller2 = self._controller(
                temp_dir,
                sync={"updated_count": 0, "due_count": 5, "pending_count": 5},
                review=_fake_review_payload({"ligue_1": {"samples": 3, "draw": 1.5, "upset": 1.0}}),
                policy=policy,
                clock=lambda: datetime(2026, 8, 18, 20, 0, 0),
            )
            report = controller2.run_cycle(cycle_id="20260818-nightly")
            gate = report["stages"]["gate"]
            self.assertTrue(gate["enforce"])
            self.assertIn("ligue_1", gate["frozen_leagues"])
            self.assertIn("ligue_1", gate["circuit_broken_leagues"])
            self.assertEqual(report["health"]["loop_status"], "watch")

    def test_stage_failure_is_isolated_and_health_degraded(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            def boom_review(base_dir, *, days, sample_limit):
                raise RuntimeError("review blew up")

            controller = LoopController(
                temp_dir,
                policy={},
                sync_fn=lambda base_dir, *, now, limit: {"updated_count": 1, "due_count": 1, "pending_count": 0},
                review_fn=boom_review,
                clock=lambda: datetime(2026, 8, 18, 20, 0, 0),
            )
            report = controller.run_cycle()
            # review 失败被 HarnessPipeline 隔离；报告仍产出，health 标记 degraded
            self.assertEqual(report["health"]["loop_status"], "degraded")
            self.assertIn("review", report["health"]["stage_failures"])
            self.assertFalse(report["harness"]["success"])
            # 报告仍应落盘
            self.assertTrue((controller.report_dir() / "20260818-200000.json").exists())

    def test_sync_failure_does_not_block_review_and_gate(self):
        """P2-1 阶段隔离：SYNC 失败不再中断 pipeline，REVIEW/GATE 仍应各自执行。"""
        with tempfile.TemporaryDirectory() as temp_dir:
            def boom_sync(base_dir, *, now, limit):
                raise RuntimeError("sync blew up")

            review_ran = {"hit": False}

            def review_fn(base_dir, *, days, sample_limit):
                review_ran["hit"] = True
                return {"completed_sample_count": 5, "reviewed_sample_count": 5}

            controller = LoopController(
                temp_dir,
                policy={},
                sync_fn=boom_sync,
                review_fn=review_fn,
                clock=lambda: datetime(2026, 8, 19, 20, 0, 0),
            )
            report = controller.run_cycle()

            # SYNC 抛错但 REVIEW/GATE 仍跑到：review_fn 被调用，gate 产出结论。
            self.assertTrue(review_ran["hit"])
            self.assertEqual(report["stages"]["review"]["completed_samples"], 5)
            self.assertIn("coverage", report["stages"]["gate"])
            # 审计口径：sync 记为失败、health degraded，但报告完整落盘。
            self.assertIn("sync", report["health"]["stage_failures"])
            self.assertEqual(report["health"]["loop_status"], "degraded")
            harness_stages = {s["stage"]: s["status"] for s in report["harness"]["stages"]}
            self.assertEqual(harness_stages.get("sync"), "failed")
            self.assertEqual(harness_stages.get("review"), "success")
            self.assertEqual(harness_stages.get("gate"), "success")

    def test_keep_reports_prunes_old_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            policy = {"observability": {"report_dir": "loop_reports", "keep_reports": 2}}
            for day in (10, 11, 12, 13):
                controller = self._controller(
                    temp_dir,
                    policy=policy,
                    clock=lambda d=day: datetime(2026, 8, d, 20, 0, 0),
                )
                controller.run_cycle(cycle_id=f"202608{day}-nightly")
            report_dir = Path(temp_dir) / ".okooo-scraper" / "runtime" / "loop_reports"
            remaining = sorted(p.name for p in report_dir.glob("*.json"))
            self.assertEqual(len(remaining), 2)
            # 保留最新两份
            self.assertEqual(remaining, ["20260812-nightly.json", "20260813-nightly.json"])

    def test_policy_merge_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            controller = LoopController(temp_dir, policy={"convergence": {"min_samples_per_league": 20}})
            self.assertEqual(controller.policy["convergence"]["min_samples_per_league"], 20)
            # 未覆盖字段回退默认
            self.assertEqual(controller.policy["convergence"]["multiplier_step_cap"], 0.05)
            self.assertFalse(controller.policy["safety_gates"]["enforce"])


class LoopPipelineStructureTest(unittest.TestCase):
    def test_pipeline_registers_three_stages_in_order(self):
        pipeline = build_loop_pipeline()
        self.assertEqual(pipeline.name, "prediction_loop")
        self.assertEqual([stage.name for stage in pipeline.stages], ["sync", "review", "gate"])


class LoopCircuitBreakSelfHealTest(unittest.TestCase):
    """Phase 3：enforce=true 时的快照保存 -> 漂移熔断回滚 -> 自愈端到端验证。

    注入真实 ReviewBiasService（临时目录 config + runtime），复用 LoopController
    的编排，确认收敛联赛被快照、漂移联赛被回退，且回退覆盖真正落盘可被下一轮读取。
    """

    def _write_config(self, base_dir, league, draw, upset=1.0):
        config_dir = Path(base_dir) / "config"
        config_dir.mkdir(parents=True, exist_ok=True)
        payload = {"outcome": {league: {"learning_multipliers": {"draw_multiplier": draw, "upset_multiplier": upset}}}}
        (config_dir / "review_bias_config.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def _controller(self, temp_dir, *, review, clock, service):
        return LoopController(
            temp_dir,
            policy={"safety_gates": {"enforce": True, "freeze_if_coverage_below": 0.6, "circuit_break_drift_above": 0.15}},
            sync_fn=lambda base_dir, *, now, limit: {"updated_count": 5, "due_count": 5, "pending_count": 0},
            review_fn=lambda base_dir, *, days, sample_limit: dict(review),
            clock=clock,
            review_bias_service=service,
        )

    def test_snapshot_then_rollback_restores_converged_multipliers(self):
        from domain.review_bias import ReviewBiasService

        with tempfile.TemporaryDirectory() as temp_dir:
            self._write_config(temp_dir, "la_liga", draw=1.0)
            service = ReviewBiasService({}, temp_dir)

            # 第一轮：la_liga 收敛（相对无上轮=对比 1.0，零变化）-> 应被快照。
            controller1 = self._controller(
                temp_dir,
                review=_fake_review_payload({"la_liga": {"samples": 10, "draw": 1.0, "upset": 1.0}}),
                clock=lambda: datetime(2026, 8, 17, 20, 0, 0),
                service=service,
            )
            report1 = controller1.run_cycle(cycle_id="20260817-nightly")
            self.assertIn("la_liga", report1["stages"]["gate"]["snapshotted_leagues"])
            self.assertEqual(service.get_snapshot("la_liga"), {"draw_multiplier": 1.0, "upset_multiplier": 1.0})

            # 第二轮：la_liga 漂到 draw=1.4（漂移 0.4 > 0.15）-> 熔断并回退到快照。
            controller2 = self._controller(
                temp_dir,
                review=_fake_review_payload({"la_liga": {"samples": 10, "draw": 1.4, "upset": 1.0}}),
                clock=lambda: datetime(2026, 8, 18, 20, 0, 0),
                service=service,
            )
            report2 = controller2.run_cycle(cycle_id="20260818-nightly")
            gate = report2["stages"]["gate"]
            self.assertIn("la_liga", gate["circuit_broken_leagues"])
            self.assertIn("la_liga", gate["rolled_back_leagues"])
            self.assertAlmostEqual(gate["rolled_back_leagues"]["la_liga"]["draw_multiplier"], 1.0)
            self.assertEqual(report2["health"]["loop_status"], "watch")

            # 自愈：回退覆盖已落盘，下一轮预测读到的就是回退后的收敛值 1.0。
            fresh = ReviewBiasService({}, temp_dir)
            self.assertAlmostEqual(
                fresh.section("outcome", "la_liga")["learning_multipliers"]["draw_multiplier"], 1.0
            )

    def test_no_snapshot_rollback_is_safe_and_records_break(self):
        from domain.review_bias import ReviewBiasService

        with tempfile.TemporaryDirectory() as temp_dir:
            self._write_config(temp_dir, "ligue_1", draw=1.0)
            service = ReviewBiasService({}, temp_dir)

            # 直接给一个大漂移但从未快照过的联赛：熔断记录成立，但回退安全空转。
            controller1 = self._controller(
                temp_dir,
                review=_fake_review_payload({"ligue_1": {"samples": 3, "draw": 1.0, "upset": 1.0}}),
                clock=lambda: datetime(2026, 8, 17, 20, 0, 0),
                service=service,
            )
            controller1.run_cycle(cycle_id="20260817-nightly")
            controller2 = self._controller(
                temp_dir,
                review=_fake_review_payload({"ligue_1": {"samples": 3, "draw": 1.5, "upset": 1.0}}),
                clock=lambda: datetime(2026, 8, 18, 20, 0, 0),
                service=service,
            )
            report = controller2.run_cycle(cycle_id="20260818-nightly")
            gate = report["stages"]["gate"]
            self.assertIn("ligue_1", gate["circuit_broken_leagues"])
            # 小样本联赛不进收敛集 -> 没有快照 -> rolled_back 为空但不报错。
            self.assertEqual(gate["rolled_back_leagues"], {})

    def test_self_heal_error_is_surfaced_and_degrades_health(self):
        """快照/回滚抛异常时不再被静默吞掉：记入 gate.self_heal_errors 且 loop_status=degraded。"""
        class _BoomService:
            def snapshot(self, league_code):
                raise RuntimeError("disk full")

            def rollback_league(self, league_code):
                raise RuntimeError("io error")

        with tempfile.TemporaryDirectory() as temp_dir:
            # 第一轮：la_liga 收敛 -> 触发 snapshot（抛异常）；同时构造大漂移触发 rollback。
            controller = self._controller(
                temp_dir,
                review=_fake_review_payload({"la_liga": {"samples": 10, "draw": 1.0, "upset": 1.0}}),
                clock=lambda: datetime(2026, 8, 17, 20, 0, 0),
                service=_BoomService(),
            )
            report = controller.run_cycle(cycle_id="20260817-nightly")
            gate = report["stages"]["gate"]
            errors = gate.get("self_heal_errors") or []
            self.assertTrue(errors)
            self.assertTrue(any(e.get("scope") == "snapshot" for e in errors))
            self.assertEqual(report["health"]["loop_status"], "degraded")
            self.assertEqual(report["health"]["self_heal_errors"], errors)

    def test_no_self_heal_errors_when_healthy(self):
        """无自愈异常时 self_heal_errors 为空，不影响 healthy 判定。"""
        from domain.review_bias import ReviewBiasService

        with tempfile.TemporaryDirectory() as temp_dir:
            self._write_config(temp_dir, "la_liga", draw=1.0)
            controller = self._controller(
                temp_dir,
                review=_fake_review_payload({"la_liga": {"samples": 10, "draw": 1.0, "upset": 1.0}}),
                clock=lambda: datetime(2026, 8, 17, 20, 0, 0),
                service=ReviewBiasService({}, temp_dir),
            )
            report = controller.run_cycle(cycle_id="20260817-nightly")
            self.assertEqual(report["stages"]["gate"].get("self_heal_errors"), [])
            self.assertEqual(report["health"]["loop_status"], "healthy")


if __name__ == "__main__":
    unittest.main()
