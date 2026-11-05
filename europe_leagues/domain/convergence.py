"""模块说明：Loop-Engineering 收敛层——对复盘产出的 recommended shift 做小样本阻尼、
跨轮 EMA 平滑与步长封顶，抑制小样本抖动、避免过拟合。

背景：learning_multipliers（draw/upset_multiplier）是 review_bias_config.json 里的静态配置量，
不随样本变化；真正会随小样本抖动的是 build_summary 复盘桶里的 recommended_draw_shift /
recommended_upset_shift。本层作用于这些 shift——这是 Loop 设计 Phase 2 的落点。

设计原则：
- 纯数据变换，不联网、不依赖 harness（domain 不反向依赖编排层）。
- 冷启动（无上一轮）时取阻尼后的原始值，不抑制首个真实信号；仅抑制后续「变化」。
- 关闭开关（shift_smoothing_enabled=false）时整体旁路，行为与 Phase 1 完全一致。
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional, Tuple

from runtime.paths import get_default_paths


# 收敛策略默认值。config/loop_policy.json 的 convergence 段存在时按字段覆盖。
DEFAULT_CONVERGENCE: Dict[str, Any] = {
    "shift_smoothing_enabled": True,
    "min_samples_per_league": 8,
    "ema_alpha": 0.3,
    "shift_step_cap": 0.006,
}

# 会被平滑的 shift 字段（成对出现在 stratified / three_layer 复盘桶里）。
SHIFT_KEYS: Tuple[str, ...] = ("recommended_draw_shift", "recommended_upset_shift")

# summary 里承载复盘桶的两个 review 段（各含 overall + by_league）。
REVIEW_SECTIONS: Tuple[str, ...] = ("outcome_stratified_review", "three_layer_outcome_review")


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return float(default)


def _load_convergence_policy(base_dir: Optional[str]) -> Dict[str, Any]:
    """从 config/loop_policy.json 读取 convergence 段；缺失/损坏时回退默认。"""
    merged = dict(DEFAULT_CONVERGENCE)
    try:
        policy_path = get_default_paths(base_dir).base_dir / "config" / "loop_policy.json"
        if policy_path.exists():
            from storage.frozen_inputs import read_text
            payload = json.loads(read_text(policy_path, encoding="utf-8"))
            section = payload.get("convergence") if isinstance(payload, dict) else None
            if isinstance(section, dict):
                for key, value in section.items():
                    if key.startswith("_"):
                        continue
                    if key in merged:
                        merged[key] = value
    except Exception:
        return dict(DEFAULT_CONVERGENCE)
    return merged


class ShiftConvergenceService:
    """对 review summary 里的 recommended shift 做收敛平滑（小样本阻尼 + EMA + 步长封顶）。"""

    def __init__(self, base_dir: Optional[str] = None, *, policy: Optional[Dict[str, Any]] = None):
        self.policy = policy if isinstance(policy, dict) else _load_convergence_policy(base_dir)

    # --- 单值平滑核心 --- #
    def _smooth_value(self, raw: float, prev: Optional[float], *, damp: float) -> Tuple[float, bool]:
        """返回 (平滑后值, 是否被步长封顶)。冷启动（prev is None）取阻尼后原值。"""
        alpha = _safe_float(self.policy.get("ema_alpha"), 0.3)
        alpha = min(1.0, max(0.0, alpha))
        step_cap = max(0.0, _safe_float(self.policy.get("shift_step_cap"), 0.006))
        damped = raw * damp
        if prev is None:
            return round(max(0.0, damped), 4), False
        smoothed = alpha * damped + (1.0 - alpha) * prev
        capped = False
        if step_cap > 0:
            lo, hi = prev - step_cap, prev + step_cap
            if smoothed > hi:
                smoothed, capped = hi, True
            elif smoothed < lo:
                smoothed, capped = lo, True
        return round(max(0.0, smoothed), 4), capped

    @staticmethod
    def _damp_factor(sample_count: int, min_samples: int) -> float:
        """样本不足时线性阻尼到 [count/min, 1]，抑制小样本把 shift 放大。"""
        if min_samples <= 0 or sample_count >= min_samples:
            return 1.0
        return max(0.0, min(1.0, sample_count / float(min_samples)))

    @staticmethod
    def _scope_sample_count(current: Dict[str, Any], scope: str) -> int:
        if scope == "overall":
            return int(current.get("completed_sample_count") or 0)
        overview = current.get("league_overview") if isinstance(current.get("league_overview"), dict) else {}
        bucket = overview.get(scope) if isinstance(overview.get(scope), dict) else {}
        return int(bucket.get("completed_count") or 0)

    @staticmethod
    def _prev_buckets(previous: Optional[Dict[str, Any]], section: str, scope: str) -> Dict[str, Any]:
        if not isinstance(previous, dict):
            return {}
        review = previous.get(section) if isinstance(previous.get(section), dict) else {}
        if scope == "overall":
            overall = review.get("overall")
            return overall if isinstance(overall, dict) else {}
        by_league = review.get("by_league") if isinstance(review.get("by_league"), dict) else {}
        bucket = by_league.get(scope)
        return bucket if isinstance(bucket, dict) else {}

    def _apply_to_bucket_map(
        self,
        current_buckets: Dict[str, Any],
        prev_buckets: Dict[str, Any],
        *,
        damp: float,
        stats: Dict[str, int],
    ) -> None:
        for key, bucket in current_buckets.items():
            if not isinstance(bucket, dict):
                continue
            prev_bucket = prev_buckets.get(key) if isinstance(prev_buckets.get(key), dict) else {}
            for shift_key in SHIFT_KEYS:
                if shift_key not in bucket:
                    continue
                raw = _safe_float(bucket.get(shift_key), 0.0)
                prev_value = prev_bucket.get(shift_key)
                prev_float = _safe_float(prev_value) if prev_value is not None else None
                smoothed, capped = self._smooth_value(raw, prev_float, damp=damp)
                if abs(smoothed - raw) > 1e-9:
                    stats["adjusted"] += 1
                if capped:
                    stats["capped"] += 1
                bucket[shift_key] = smoothed

    def apply_to_summary(
        self,
        current: Dict[str, Any],
        previous: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """就地平滑 current 里的 recommended shift，并把收敛元数据写入 current['convergence']。返回 current。"""
        enabled = bool(self.policy.get("shift_smoothing_enabled", True))
        meta: Dict[str, Any] = {
            "enabled": enabled,
            "policy": {
                "ema_alpha": _safe_float(self.policy.get("ema_alpha"), 0.3),
                "shift_step_cap": _safe_float(self.policy.get("shift_step_cap"), 0.006),
                "min_samples_per_league": int(self.policy.get("min_samples_per_league") or 0),
            },
            "adjusted_shift_count": 0,
            "capped_shift_count": 0,
            "damped_scopes": [],
        }
        if not enabled or not isinstance(current, dict):
            current["convergence"] = meta
            return current

        min_samples = int(self.policy.get("min_samples_per_league") or 0)
        stats = {"adjusted": 0, "capped": 0}
        for section in REVIEW_SECTIONS:
            review = current.get(section) if isinstance(current.get(section), dict) else None
            if not review:
                continue
            scopes: Dict[str, Dict[str, Any]] = {}
            if isinstance(review.get("overall"), dict):
                scopes["overall"] = review["overall"]
            by_league = review.get("by_league") if isinstance(review.get("by_league"), dict) else {}
            for code, buckets in by_league.items():
                if isinstance(buckets, dict):
                    scopes[str(code)] = buckets
            for scope, buckets in scopes.items():
                sample_count = self._scope_sample_count(current, scope)
                damp = self._damp_factor(sample_count, min_samples)
                if damp < 1.0 and scope not in meta["damped_scopes"]:
                    meta["damped_scopes"].append(scope)
                self._apply_to_bucket_map(
                    buckets,
                    self._prev_buckets(previous, section, scope),
                    damp=damp,
                    stats=stats,
                )

        meta["adjusted_shift_count"] = stats["adjusted"]
        meta["capped_shift_count"] = stats["capped"]
        meta["damped_scopes"] = sorted(meta["damped_scopes"])
        current["convergence"] = meta
        return current
