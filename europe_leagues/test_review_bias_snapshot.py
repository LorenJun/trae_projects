"""护栏层（domain/review_bias.py）快照与回滚单元测试（Loop-Engineering Phase 3）。

覆盖：快照保存/读取、漂移熔断回滚到快照、override 叠加进 section("outcome")、
无快照时回滚安全降级、清除覆盖。全部落临时 runtime 目录，不触碰真实配置/数据。
"""

import json
import tempfile
import unittest
from pathlib import Path

from domain.review_bias import ReviewBiasService


def _write_config(base_dir: str, outcome_overrides: dict) -> None:
    """写一份最小 review_bias_config.json，用于设定某联赛的 learning_multipliers 初值。"""
    config_dir = Path(base_dir) / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    payload = {"outcome": outcome_overrides}
    (config_dir / "review_bias_config.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )


class SnapshotRollbackTest(unittest.TestCase):
    def test_snapshot_captures_config_multipliers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            _write_config(temp_dir, {"la_liga": {"learning_multipliers": {"draw_multiplier": 1.1, "upset_multiplier": 0.95}}})
            svc = ReviewBiasService({}, temp_dir)
            snap = svc.snapshot("la_liga")
            self.assertEqual(snap, {"draw_multiplier": 1.1, "upset_multiplier": 0.95})
            # 快照落盘，可被重新读取。
            self.assertEqual(svc.get_snapshot("la_liga"), {"draw_multiplier": 1.1, "upset_multiplier": 0.95})

    def test_rollback_restores_snapshot_and_overrides_section(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            _write_config(temp_dir, {"la_liga": {"learning_multipliers": {"draw_multiplier": 1.0, "upset_multiplier": 1.0}}})
            svc = ReviewBiasService({}, temp_dir)
            # 收敛点存快照 draw=1.0。
            svc.snapshot("la_liga")

            # 模拟学偏后配置漂到 draw=1.4：新建服务读到漂移后的配置。
            _write_config(temp_dir, {"la_liga": {"learning_multipliers": {"draw_multiplier": 1.4, "upset_multiplier": 1.0}}})
            svc2 = ReviewBiasService({}, temp_dir)
            self.assertAlmostEqual(svc2.section("outcome", "la_liga")["learning_multipliers"]["draw_multiplier"], 1.4)

            # 触发熔断回滚：应回退到快照 draw=1.0，且 section 反映覆盖。
            restored = svc2.rollback_league("la_liga")
            self.assertEqual(restored, {"draw_multiplier": 1.0, "upset_multiplier": 1.0})
            section = svc2.section("outcome", "la_liga")["learning_multipliers"]
            self.assertAlmostEqual(section["draw_multiplier"], 1.0)
            self.assertTrue(section.get("rolled_back"))

    def test_override_persists_across_service_instances(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            _write_config(temp_dir, {"la_liga": {"learning_multipliers": {"draw_multiplier": 1.0, "upset_multiplier": 1.0}}})
            svc = ReviewBiasService({}, temp_dir)
            svc.snapshot("la_liga")
            svc.rollback_league("la_liga")
            # 新实例（如下一轮预测进程）应读到已生效的回退覆盖。
            fresh = ReviewBiasService({}, temp_dir)
            self.assertAlmostEqual(fresh.section("outcome", "la_liga")["learning_multipliers"]["draw_multiplier"], 1.0)

    def test_rollback_without_snapshot_is_safe_noop(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            svc = ReviewBiasService({}, temp_dir)
            self.assertEqual(svc.rollback_league("serie_a"), {})
            # 无快照 -> 不写覆盖，section 不含 rolled_back 标记。
            self.assertNotIn("rolled_back", svc.section("outcome", "serie_a").get("learning_multipliers", {}))

    def test_clear_override_removes_rollback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            _write_config(temp_dir, {"la_liga": {"learning_multipliers": {"draw_multiplier": 1.0, "upset_multiplier": 1.0}}})
            svc = ReviewBiasService({}, temp_dir)
            svc.snapshot("la_liga")
            svc.rollback_league("la_liga")
            self.assertTrue(svc.clear_override("la_liga"))
            # 清除后再读为无覆盖，且重复清除返回 False。
            self.assertNotIn("rolled_back", svc.section("outcome", "la_liga").get("learning_multipliers", {}))
            self.assertFalse(svc.clear_override("la_liga"))

    def test_snapshot_prefers_active_override_value(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            _write_config(temp_dir, {"la_liga": {"learning_multipliers": {"draw_multiplier": 1.0, "upset_multiplier": 1.0}}})
            svc = ReviewBiasService({}, temp_dir)
            svc.snapshot("la_liga")
            svc.rollback_league("la_liga")  # 覆盖生效 draw=1.0
            # 即便当前配置漂到 1.5，只要覆盖仍生效，新快照应取覆盖后的收敛值 1.0。
            _write_config(temp_dir, {"la_liga": {"learning_multipliers": {"draw_multiplier": 1.5, "upset_multiplier": 1.0}}})
            svc2 = ReviewBiasService({}, temp_dir)
            snap = svc2.snapshot("la_liga")
            self.assertAlmostEqual(snap["draw_multiplier"], 1.0)


if __name__ == "__main__":
    unittest.main()
