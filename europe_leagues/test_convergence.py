"""收敛层（domain/convergence.py）单元测试。

覆盖：关闭开关旁路、冷启动阻尼、跨轮 EMA 平滑、步长封顶、小样本阻尼、元数据统计。
纯数据变换测试，不联网、不读真实 summary。
"""

import unittest

from domain.convergence import ShiftConvergenceService


def _summary(*, stratified_overall=None, by_league=None, completed=100, overview=None):
    return {
        "completed_sample_count": completed,
        "league_overview": overview or {},
        "outcome_stratified_review": {
            "overall": stratified_overall or {},
            "by_league": by_league or {},
        },
        "three_layer_outcome_review": {"overall": {}, "by_league": {}},
    }


class ShiftConvergenceServiceTest(unittest.TestCase):
    def test_disabled_bypasses_and_marks_meta(self):
        svc = ShiftConvergenceService(policy={"shift_smoothing_enabled": False})
        summary = _summary(stratified_overall={
            "home:deep": {"recommended_draw_shift": 0.02, "recommended_upset_shift": 0.01},
        })
        out = svc.apply_to_summary(summary)
        self.assertFalse(out["convergence"]["enabled"])
        # 关闭时原值不动
        self.assertEqual(out["outcome_stratified_review"]["overall"]["home:deep"]["recommended_draw_shift"], 0.02)

    def test_cold_start_takes_damped_raw_without_ema(self):
        # 无 previous、样本充足 -> damp=1，冷启动直接取原值（不与 0 做 EMA 拉低）。
        svc = ShiftConvergenceService(policy={
            "shift_smoothing_enabled": True, "min_samples_per_league": 8,
            "ema_alpha": 0.3, "shift_step_cap": 0.006,
        })
        summary = _summary(stratified_overall={
            "home:deep": {"recommended_draw_shift": 0.02, "recommended_upset_shift": 0.0},
        })
        out = svc.apply_to_summary(summary, previous=None)
        bucket = out["outcome_stratified_review"]["overall"]["home:deep"]
        self.assertEqual(bucket["recommended_draw_shift"], 0.02)

    def test_ema_smooths_towards_previous(self):
        svc = ShiftConvergenceService(policy={
            "shift_smoothing_enabled": True, "min_samples_per_league": 0,
            "ema_alpha": 0.5, "shift_step_cap": 0.0,  # 关闭步长封顶，单看 EMA
        })
        current = _summary(stratified_overall={
            "home:deep": {"recommended_draw_shift": 0.04, "recommended_upset_shift": 0.0},
        })
        previous = {
            "outcome_stratified_review": {
                "overall": {"home:deep": {"recommended_draw_shift": 0.02, "recommended_upset_shift": 0.0}},
                "by_league": {},
            },
            "three_layer_outcome_review": {"overall": {}, "by_league": {}},
        }
        out = svc.apply_to_summary(current, previous)
        # 0.5*0.04 + 0.5*0.02 = 0.03
        self.assertAlmostEqual(out["outcome_stratified_review"]["overall"]["home:deep"]["recommended_draw_shift"], 0.03, places=4)
        self.assertGreaterEqual(out["convergence"]["adjusted_shift_count"], 1)

    def test_step_cap_limits_change_from_previous(self):
        svc = ShiftConvergenceService(policy={
            "shift_smoothing_enabled": True, "min_samples_per_league": 0,
            "ema_alpha": 1.0, "shift_step_cap": 0.006,  # alpha=1 -> 目标=原值，但被步长封顶
        })
        current = _summary(stratified_overall={
            "home:deep": {"recommended_draw_shift": 0.05, "recommended_upset_shift": 0.0},
        })
        previous = {
            "outcome_stratified_review": {
                "overall": {"home:deep": {"recommended_draw_shift": 0.02, "recommended_upset_shift": 0.0}},
                "by_league": {},
            },
            "three_layer_outcome_review": {"overall": {}, "by_league": {}},
        }
        out = svc.apply_to_summary(current, previous)
        # prev=0.02，step_cap=0.006 -> 封顶到 0.026，而非跳到 0.05
        self.assertAlmostEqual(out["outcome_stratified_review"]["overall"]["home:deep"]["recommended_draw_shift"], 0.026, places=4)
        self.assertGreaterEqual(out["convergence"]["capped_shift_count"], 1)

    def test_small_sample_league_is_damped(self):
        svc = ShiftConvergenceService(policy={
            "shift_smoothing_enabled": True, "min_samples_per_league": 10,
            "ema_alpha": 0.3, "shift_step_cap": 0.0,
        })
        summary = _summary(
            by_league={"ligue_1": {"home:deep": {"recommended_draw_shift": 0.02, "recommended_upset_shift": 0.0}}},
            overview={"ligue_1": {"completed_count": 5}},  # 5/10 -> damp=0.5
        )
        out = svc.apply_to_summary(summary, previous=None)
        bucket = out["outcome_stratified_review"]["by_league"]["ligue_1"]["home:deep"]
        # 冷启动取阻尼后原值：0.02 * 0.5 = 0.01
        self.assertAlmostEqual(bucket["recommended_draw_shift"], 0.01, places=4)
        self.assertIn("ligue_1", out["convergence"]["damped_scopes"])

    def test_meta_records_policy_digest(self):
        svc = ShiftConvergenceService(policy={
            "shift_smoothing_enabled": True, "min_samples_per_league": 8,
            "ema_alpha": 0.3, "shift_step_cap": 0.006,
        })
        out = svc.apply_to_summary(_summary(), previous=None)
        meta = out["convergence"]
        self.assertTrue(meta["enabled"])
        self.assertEqual(meta["policy"]["ema_alpha"], 0.3)
        self.assertEqual(meta["policy"]["shift_step_cap"], 0.006)
        self.assertEqual(meta["policy"]["min_samples_per_league"], 8)


if __name__ == "__main__":
    unittest.main()
