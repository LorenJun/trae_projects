"""Review bias configuration and reusable adjustment helpers."""

from __future__ import annotations

import json
from storage._jsonio import atomic_write_json, json_transaction
from storage.frozen_inputs import read_text
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class ReviewBiasService:
    DEFAULT_REVIEW_BIAS_CONFIG: Dict[str, Any] = {
        "outcome": {
            "context_floors": {
                "home:unknown": {"draw_shift": 0.011, "upset_shift": 0.0158},
                "home:level_medium": {"draw_shift": 0.02, "upset_shift": 0.016},
                "home:unknown:market_opposes": {"draw_shift": 0.012, "upset_shift": 0.022},
                "home:level_medium:strong_support": {"draw_shift": 0.012, "upset_shift": 0.01},
                "away:level_shallow:draw_guarded": {"draw_shift": 0.014, "upset_shift": 0.008},
            },
            "motivation_risk": {
                "enabled": True,
                "min_score": 8.0,
                "base_draw_shift": 0.006,
                "base_side_shift": 0.008,
                "max_draw_shift": 0.02,
                "max_side_shift": 0.024,
            },
            "league_tag_bias": {
                "home_bias": {"draw_shift": 0.01, "upset_shift": 0.008},
                "draw_bias": {"draw_shift": 0.01},
                "away_upset_bias": {"upset_shift": 0.008},
            },
            "scenario_shifts": {
                "strong_home_shallow_line": {"draw_shift": 0.012, "upset_shift": 0.008},
                "away_shallow_market_doubt": {"draw_shift": 0.014, "home_shift": 0.008},
                "balanced_draw_guard": {"draw_shift": 0.014},
            },
            "fragile_home_favorite": {
                "enabled": True,
                "lead_max": 0.12,
                "min_evidence": 2,
                "draw_shift": 0.012,
                "draw_shift_floor": 0.008,
                "upset_shift": 0.022,
                "strong_away_shift": 0.03,
                "max_draw_ratio_vs_away": 0.58,
                "motivation_bonus": 0.006,
                "mismatch_bonus": 0.006,
                "euro_support_buckets": ["market_opposes", "draw_guarded", "draw_live", "draw_soft", "unknown"],
                "narrow_away_bump": {
                    "enabled": True,
                    "target_buckets": ["home:unknown", "home:level_ball", "home:level_medium"],
                    "min_away_shift": 0.02,
                    "bump": 0.005,
                    "max_away_shift": 0.034,
                    "blocked_euro_support_buckets": ["draw_guarded", "draw_live", "draw_soft"],
                    "blocked_scenarios": ["balanced_draw_guard"],
                    "near_tie_draw_trim": {
                        "enabled": True,
                        "draw_away_gap_max": 0.004,
                        "max_trim": 0.003,
                        "target_margin": 0.0006,
                        "blocked_goal_pressures": ["under"],
                        "blocked_ou_signals": ["under_water_drop", "ou_line_down"]
                    }
                },
            },
            "fragile_away_favorite": {
                # 对称版「脆弱客队热门」：预测客胜(top=away_win)但实力-盘口错配指向
                # 主队(弱队)不败/平局时，把概率从客胜平移到平局/主胜，让冷门预警方向
                # 真正进入最终胜平负权重（而非仅旁路展示）。数值镜像 fragile_home_favorite。
                "enabled": True,
                "lead_max": 0.12,
                "min_evidence": 2,
                "draw_shift": 0.012,
                "draw_shift_floor": 0.008,
                "home_shift": 0.022,
                "strong_home_shift": 0.03,
                "max_draw_ratio_vs_home": 0.58,
                "motivation_bonus": 0.006,
                "mismatch_bonus": 0.006,
                "euro_support_buckets": ["market_opposes", "draw_guarded", "draw_live", "draw_soft", "unknown"],
            },
            "learning_multipliers": {
                "draw_multiplier": 1.0,
                "upset_multiplier": 1.0,
                "stratified_max_draw_shift": 0.02,
                "stratified_max_upset_shift": 0.016,
                "three_layer_max_draw_shift": 0.024,
                "three_layer_max_upset_shift": 0.02
            },
            "premier_league": {
                "home_draw_relief": {
                    "enabled": True,
                    "home_prob_max": 0.41,
                    "draw_prob_min": 0.33,
                    "away_prob_min": 0.25,
                    "draw_shift": 0.036,
                    "strong_away_shift": 0.03,
                    "balanced_away_floor": 0.024,
                    "max_draw_ratio_vs_away": 1.15,
                    "allowed_buckets": ["level_ball", "level_shallow", "level_medium", "unknown"],
                    "follow_through": {
                        "enabled": True,
                        "draw_away_gap_max": 0.06,
                        "max_trim": 0.032,
                        "target_margin": 0.0012
                    }
                }
            },
            "ligue_1": {
                "home_away_relief": {
                    "enabled": True,
                    "home_prob_max": 0.41,
                    "draw_prob_min": 0.32,
                    "away_prob_min": 0.24,
                    "lead_max": 0.08,
                    "away_shift": 0.021,
                    "draw_shift_floor": 0.012,
                    "max_draw_ratio_vs_away": 0.72,
                    "allowed_buckets": ["level_ball", "level_shallow", "level_medium", "unknown"]
                }
            },
            "serie_a": {
                "home_draw_guard_relief": {
                    "enabled": True,
                    "min_risk_score": 14.0,
                    "home_prob_max": 0.42,
                    "draw_prob_min": 0.3,
                    "away_prob_min": 0.255,
                    "lead_max": 0.11,
                    "away_shift": 0.03,
                    "max_draw_ratio_vs_away": 0.75,
                    "allowed_buckets": ["level_medium"],
                    "allowed_euro_support_buckets": ["draw_guarded"],
                    "allowed_goal_pressures": ["under"]
                },
                "draw_to_away_relief": {
                    "enabled": True,
                    "draw_prob_max": 0.385,
                    "home_prob_max": 0.34,
                    "away_prob_min": 0.29,
                    "gap_max": 0.085,
                    "shift": 0.046,
                    "allowed_buckets": ["level_ball", "level_shallow", "unknown"]
                }
            },
        },
        "score": {
            "open_match_total_threshold": 2.8,
            "strong_open_match_total_threshold": 3.1,
            "motivation_risk_min_score": 8.0,
            "home_open_template": {
                "1-0": 0.78,
                "2-0": 0.88,
                "2-1": 1.14,
                "3-0": 1.04,
                "3-1": 1.14,
            },
            "away_open_template": {
                "0-1": 0.82,
                "0-2": 1.02,
                "1-2": 1.14,
                "0-3": 1.06,
                "1-3": 1.14,
            },
            "draw_open_template": {
                "0-0": 0.8,
                "1-1": 0.88,
                "2-2": 1.16,
                "3-3": 1.06,
            },
            "serie_a_away_relief": {
                "enabled": True,
                "min_risk_score": 14.0,
                "allowed_buckets": ["level_medium"],
                "allowed_euro_support_buckets": ["draw_guarded", "market_opposes"],
                "allowed_goal_pressures": ["under"],
                "draw_as_coverage_only": True,
                "template_factors": {
                    "0-1": 1.18,
                    "0-2": 1.12,
                    "1-2": 1.1,
                    "0-0": 0.76,
                    "1-1": 0.84,
                },
                "preferred_coverage_scores": ["0-1", "0-2", "1-2"],
            },
            "bundesliga": {
                "home_open_template": {
                    "1-0": 0.74,
                    "2-0": 0.86,
                    "2-1": 1.15,
                    "3-0": 1.1,
                    "3-1": 1.18,
                },
                "away_open_template": {
                    "0-1": 0.8,
                    "0-2": 1.04,
                    "1-2": 1.16,
                    "0-3": 1.08,
                    "1-3": 1.18,
                },
            },
        },
        "over_under": {
            "base_over_shift": 0.04,
            "base_under_shift": 0.006,
            "line_window": [2.5, 3.0, 3.5],
            "bundesliga": {
                "base_over_shift": 0.04,
                "base_under_shift": 0.006,
            },
            "world_cup": {
                "base_over_shift": 0.045,
                "base_under_shift": 0.004,
            },
        },
        "total_goals": {
            "line_window": [2.5, 3.0, 3.5],
            "base_over_shift": 0.035,
            "base_under_shift": 0.01,
            "max_total_shift": 0.06,
            "low_bucket_keys": ["0", "1", "2"],
            "high_bucket_targets": {
                "3": 0.45,
                "4": 0.3,
                "5": 0.17,
                "6": 0.06,
                "7+": 0.02
            },
            "bundesliga": {
                "base_over_shift": 0.04,
                "max_total_shift": 0.065
            },
            "world_cup": {
                "base_over_shift": 0.055,
                "base_under_shift": 0.004,
                "max_total_shift": 0.09,
                "high_bucket_targets": {
                    "3": 0.34,
                    "4": 0.3,
                    "5": 0.2,
                    "6": 0.1,
                    "7+": 0.06
                }
            }
        },
    }

    def __init__(self, league_config: Dict[str, Dict[str, Any]], base_dir: Optional[str] = None):
        self.league_config = league_config or {}
        self.base_dir = Path(base_dir).resolve() if base_dir else Path(__file__).resolve().parent.parent
        self.config = self._load_review_bias_config()

    # ------------------------------------------------------------------ #
    # Loop-Engineering 护栏层（Phase 3）：learning_multipliers 快照与回滚。
    #
    # learning_multipliers 是 review_bias_config.json 里的静态配置量。为了让漂移
    # 熔断可以「回退到上一个已收敛状态」而又不改写受版本管理的配置文件，这里引入两份
    # 运行期旁路文件（落 .okooo-scraper/runtime/）：
    #   - learning_multiplier_snapshots.json：各联赛「已收敛」的 draw/upset_multiplier 快照；
    #   - learning_multiplier_overrides.json：当前生效的回退覆盖（section() 会叠加在配置之上）。
    # 快照与覆盖都是 draw_multiplier/upset_multiplier 两个标量，回滚时把覆盖写成快照值，
    # 下一轮复盘读到的就是回退后的（好）值——闭环由此自愈。
    # ------------------------------------------------------------------ #

    _SNAPSHOT_FILENAME = "learning_multiplier_snapshots.json"
    _OVERRIDE_FILENAME = "learning_multiplier_overrides.json"
    _SNAPSHOT_KEYS: Tuple[str, ...] = ("draw_multiplier", "upset_multiplier")

    def _runtime_path(self, filename: str) -> Path:
        runtime_dir = self.base_dir / ".okooo-scraper" / "runtime"
        runtime_dir.mkdir(parents=True, exist_ok=True)
        return runtime_dir / filename

    @staticmethod
    def _read_json_map(path: Path) -> Dict[str, Any]:
        if not path.exists():
            return {}
        try:
            payload = json.loads(read_text(path, encoding="utf-8"))
        except Exception:
            return {}
        return payload if isinstance(payload, dict) else {}

    def _resolved_multipliers(self, league_code: Optional[str]) -> Dict[str, float]:
        """读配置里该联赛（缺失回退 overall）当前的 learning_multipliers 标量。"""
        block = self.config.get("outcome") if isinstance(self.config.get("outcome"), dict) else {}
        overall = block.get("learning_multipliers") if isinstance(block.get("learning_multipliers"), dict) else {}
        league_block = block.get(str(league_code or "").strip()) if league_code else None
        league_mult = league_block.get("learning_multipliers") if isinstance(league_block, dict) and isinstance(league_block.get("learning_multipliers"), dict) else {}
        merged = {**overall, **league_mult}
        return {
            key: float(self._safe_float(merged.get(key)) if self._safe_float(merged.get(key)) is not None else 1.0)
            for key in self._SNAPSHOT_KEYS
        }

    def snapshot(self, league_code: str) -> Dict[str, float]:
        """把该联赛当前（含已生效覆盖后的）learning_multipliers 存为「已收敛」快照，返回快照值。"""
        code = str(league_code or "").strip()
        if not code:
            return {}
        overrides = self._read_json_map(self._runtime_path(self._OVERRIDE_FILENAME))
        override = overrides.get(code) if isinstance(overrides.get(code), dict) else {}
        base = self._resolved_multipliers(code)
        current = {
            key: float(self._safe_float(override.get(key)) if self._safe_float(override.get(key)) is not None else base[key])
            for key in self._SNAPSHOT_KEYS
        }
        snap_path = self._runtime_path(self._SNAPSHOT_FILENAME)
        with json_transaction(snap_path):
            snapshots = self._read_json_map(snap_path)
            snapshots[code] = {**current, "updated_at": datetime.now().isoformat()}
            atomic_write_json(snap_path, snapshots)
        return current

    def get_snapshot(self, league_code: str) -> Dict[str, float]:
        """读取该联赛已保存的收敛快照（只含 multiplier 标量，无则空 dict）。"""
        code = str(league_code or "").strip()
        snapshots = self._read_json_map(self._runtime_path(self._SNAPSHOT_FILENAME))
        snap = snapshots.get(code) if isinstance(snapshots.get(code), dict) else {}
        return {key: float(snap[key]) for key in self._SNAPSHOT_KEYS if self._safe_float(snap.get(key)) is not None}

    def rollback_league(self, league_code: str) -> Dict[str, float]:
        """漂移熔断触发：把该联赛的 learning_multipliers 覆盖回退到上一个收敛快照。

        返回回退后生效的 multiplier 标量。无可用快照时不写覆盖并返回空 dict（调用方据此判断是否回退成功）。
        """
        code = str(league_code or "").strip()
        if not code:
            return {}
        snap = self.get_snapshot(code)
        if not snap:
            return {}
        over_path = self._runtime_path(self._OVERRIDE_FILENAME)
        with json_transaction(over_path):
            overrides = self._read_json_map(over_path)
            overrides[code] = {**snap, "rolled_back_at": datetime.now().isoformat()}
            atomic_write_json(over_path, overrides)
        return snap

    def clear_override(self, league_code: str) -> bool:
        """清除该联赛的回退覆盖（收敛恢复后可调用），返回是否有覆盖被清除。"""
        code = str(league_code or "").strip()
        over_path = self._runtime_path(self._OVERRIDE_FILENAME)
        with json_transaction(over_path):
            overrides = self._read_json_map(over_path)
            if code not in overrides:
                return False
            overrides.pop(code)
            atomic_write_json(over_path, overrides)
        return True

    def _active_override(self, league_code: Optional[str]) -> Dict[str, float]:
        code = str(league_code or "").strip()
        if not code:
            return {}
        overrides = self._read_json_map(self._runtime_path(self._OVERRIDE_FILENAME))
        override = overrides.get(code) if isinstance(overrides.get(code), dict) else {}
        return {key: float(override[key]) for key in self._SNAPSHOT_KEYS if self._safe_float(override.get(key)) is not None}

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        try:
            if value in (None, ""):
                return None
            return float(value)
        except Exception:
            return None

    @classmethod
    def _deep_merge_dict(cls, base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
        merged = dict(base or {})
        for key, value in (override or {}).items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = cls._deep_merge_dict(merged.get(key) or {}, value)
            else:
                merged[key] = value
        return merged

    def _load_review_bias_config(self) -> Dict[str, Any]:
        config = dict(self.DEFAULT_REVIEW_BIAS_CONFIG)
        config_path = self.base_dir / "config" / "review_bias_config.json"
        if not config_path.exists():
            return config
        try:
            payload = json.loads(read_text(config_path, encoding="utf-8"))
        except Exception:
            return config
        if not isinstance(payload, dict):
            return config
        return self._deep_merge_dict(config, payload)

    def section(self, name: str, league_code: Optional[str]) -> Dict[str, Any]:
        block = self.config.get(name)
        if not isinstance(block, dict):
            return {}
        merged = {k: v for k, v in block.items() if k not in self.league_config}
        league_block = block.get(str(league_code or "").strip())
        if isinstance(league_block, dict):
            merged = self._deep_merge_dict(merged, league_block)
        # Phase 3 护栏自愈：outcome 段的 learning_multipliers 若存在生效的回退覆盖
        # （漂移熔断把该联赛回退到收敛快照），在这里叠加覆盖，使回退真正进入下一轮预测。
        if name == "outcome":
            override = self._active_override(league_code)
            if override:
                lm = merged.get("learning_multipliers")
                lm = dict(lm) if isinstance(lm, dict) else {}
                lm.update(override)
                lm["rolled_back"] = True
                merged["learning_multipliers"] = lm
        return merged

    @staticmethod
    def extract_motivation_risk(
        *,
        upset_potential: Optional[Dict[str, Any]] = None,
        match_intelligence: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if isinstance(upset_potential, dict) and isinstance(upset_potential.get("motivation_risk"), dict):
            return upset_potential.get("motivation_risk") or {}
        if isinstance(match_intelligence, dict):
            motivation = match_intelligence.get("motivation") if isinstance(match_intelligence.get("motivation"), dict) else {}
            if isinstance(motivation.get("risk_signal"), dict):
                return motivation.get("risk_signal") or {}
        return {}

    def apply_review_over_under_adjustment(
        self,
        *,
        over_under: Dict[str, Any],
        league_code: Optional[str],
        review_learning: Optional[Dict[str, Any]],
        match_intelligence: Optional[Dict[str, Any]] = None,
        suppress_over_shift: bool = False,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        diag: Dict[str, Any] = {"applied": False, "signals": []}
        if not isinstance(over_under, dict) or not over_under.get("available"):
            diag["reason"] = "over_under_unavailable"
            return over_under, diag
        line = self._safe_float(over_under.get("line"))
        over_prob = self._safe_float(over_under.get("over"))
        under_prob = self._safe_float(over_under.get("under"))
        if line is None or over_prob is None or under_prob is None:
            diag["reason"] = "invalid_over_under_payload"
            return over_under, diag
        learning = review_learning if isinstance(review_learning, dict) else {}
        ou_bias = learning.get("over_under_bias") if isinstance(learning.get("over_under_bias"), dict) else {}
        ou_cfg = self.section("over_under", league_code)
        line_window = [float(item) for item in (ou_cfg.get("line_window") or [2.5, 3.0, 3.5]) if isinstance(item, (int, float))]
        near_focus_line = any(abs(line - focus_line) <= 0.26 for focus_line in line_window) if line_window else True
        recommended_over_shift = float(ou_bias.get("recommended_over_shift") or 0.0)
        recommended_under_shift = float(ou_bias.get("recommended_under_shift") or 0.0)
        base_over_shift = max(recommended_over_shift, float(ou_cfg.get("base_over_shift") or 0.0))
        base_under_shift = max(recommended_under_shift, float(ou_cfg.get("base_under_shift") or 0.0))
        motivation_risk = self.extract_motivation_risk(match_intelligence=match_intelligence)
        motivation_bonus = 0.0
        if bool(motivation_risk.get("supports_upset")) and float(motivation_risk.get("score") or 0.0) >= 0.18:
            motivation_bonus = 0.006
        adjusted = dict(over_under)
        effect = ""
        shift = 0.0
        # 高盘口小球偏置：当盘口被抬高（line >= high_line_under_bias.line_min）时，
        # 部分低进球联赛（如意甲）模型会盲目跟随「抬盘诱大」判 over，但实际防守型
        # 联赛在高盘口下 under 命中率显著更高。这里对高盘口场施加定向 under 推移，
        # 优先于常规 near_focus_line 分支。仅在联赛显式配置该块时生效。
        #
        # 低盘口小球保护：2026-08 的意甲回测显示，高盘口问题已被 high_line_under_bias
        # 基本修掉，新的主要拖累转移到 <=2.25 的低线场。这里增加一个更窄的 low_line_under_bias：
        # 只在 low line 且 over 只是轻微占优时，把模型从轻微 over 拉回 under；若 over edge 已显著，
        # 则直接放弃这条保护，不覆盖本来就该走 over 的低线比赛。
        high_line_cfg = ou_cfg.get("high_line_under_bias") if isinstance(ou_cfg.get("high_line_under_bias"), dict) else {}
        high_line_min = self._safe_float(high_line_cfg.get("line_min"))
        high_line_shift = self._safe_float(high_line_cfg.get("shift"))
        low_line_cfg = ou_cfg.get("low_line_under_bias") if isinstance(ou_cfg.get("low_line_under_bias"), dict) else {}
        low_line_max = self._safe_float(low_line_cfg.get("line_max"))
        low_line_shift = self._safe_float(low_line_cfg.get("shift"))
        low_line_margin_max = self._safe_float(low_line_cfg.get("over_edge_max"))
        if high_line_min is not None and high_line_shift and line > high_line_min:
            shift = float(high_line_shift)
            adjusted["over"] = max(0.0, over_prob - shift)
            adjusted["under"] = min(1.0, under_prob + shift)
            effect = "review-bias-high-line-under"
            diag["signals"].append("review-ou-high-line-under-bias")
        elif low_line_max is not None and line <= low_line_max:
            if (
                low_line_shift
                and over_prob >= under_prob
                and (
                    low_line_margin_max is None
                    or (over_prob - under_prob) <= low_line_margin_max
                )
            ):
                shift = float(low_line_shift)
                adjusted["over"] = max(0.0, over_prob - shift)
                adjusted["under"] = min(1.0, under_prob + shift)
                effect = "review-bias-low-line-under"
                diag["signals"].append("review-ou-low-line-under-bias")
            else:
                diag["reason"] = "review_low_line_not_triggered"
                return adjusted, diag
        elif near_focus_line and under_prob >= over_prob:
            if suppress_over_shift:
                # 市场已明确「钱压小球」（小球侧底水 / 大小球盘口显式偏小）：
                # 禁用复盘纠偏的「补大球」上抬，避免把已压到小球侧的 over 概率重新顶回大球。
                # 仅否决这一条 over-push 分支，under-protection 分支不受影响。
                diag["reason"] = "under_low_water_veto"
                return adjusted, diag
            shift = min(0.08, base_over_shift + motivation_bonus)
            adjusted["over"] = min(1.0, over_prob + shift)
            adjusted["under"] = max(0.0, under_prob - shift)
            effect = "review-bias-over"
            diag["signals"].append("review-ou-reduce-under-bias")
        elif near_focus_line and over_prob > under_prob and base_under_shift > 0:
            shift = min(0.03, base_under_shift)
            adjusted["over"] = max(0.0, over_prob - shift)
            adjusted["under"] = min(1.0, under_prob + shift)
            effect = "review-bias-under"
            diag["signals"].append("review-ou-under-protection")
        else:
            diag["reason"] = "review_bias_not_triggered"
            return adjusted, diag
        total = float(adjusted.get("over") or 0.0) + float(adjusted.get("under") or 0.0)
        if total > 0:
            adjusted["over"] = float(adjusted.get("over") or 0.0) / total
            adjusted["under"] = float(adjusted.get("under") or 0.0) / total
        diag.update(
            {
                "applied": True,
                "reason": effect,
                "line": round(line, 3),
                "shift": round(shift, 4),
                "near_focus_line": near_focus_line,
                "bias_scope": learning.get("over_under_bias_scope") if isinstance(learning, dict) else "",
                "adjusted": {
                    "over": round(float(adjusted.get("over") or 0.0), 6),
                    "under": round(float(adjusted.get("under") or 0.0), 6),
                },
            }
        )
        return adjusted, diag

    def apply_review_total_goals_adjustment(
        self,
        *,
        total_goals: Dict[str, Any],
        league_code: Optional[str],
        review_learning: Optional[Dict[str, Any]],
        over_under: Optional[Dict[str, Any]] = None,
        match_intelligence: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        diag: Dict[str, Any] = {"applied": False, "signals": []}
        if not isinstance(total_goals, dict) or not total_goals.get("available"):
            diag["reason"] = "unavailable_total_goals"
            return total_goals, diag
        buckets = {str(key): float(value or 0.0) for key, value in (total_goals.get("buckets") or {}).items()}
        if not buckets:
            diag["reason"] = "missing_buckets"
            return total_goals, diag
        learning = review_learning if isinstance(review_learning, dict) else {}
        tg_cfg = self.section("total_goals", league_code)
        ou_bias = learning.get("over_under_bias") if isinstance(learning.get("over_under_bias"), dict) else {}
        line = self._safe_float((over_under or {}).get("line")) if isinstance(over_under, dict) else None
        over_prob = self._safe_float((over_under or {}).get("over")) if isinstance(over_under, dict) else None
        under_prob = self._safe_float((over_under or {}).get("under")) if isinstance(over_under, dict) else None
        line_window = [float(item) for item in (tg_cfg.get("line_window") or [2.5, 3.0, 3.5]) if isinstance(item, (int, float))]
        near_focus_line = bool(line is not None and any(abs(line - focus_line) <= 0.26 for focus_line in line_window))
        base_over_shift = max(float(ou_bias.get("recommended_over_shift") or 0.0), float(tg_cfg.get("base_over_shift") or 0.0))
        base_under_shift = max(float(ou_bias.get("recommended_under_shift") or 0.0), float(tg_cfg.get("base_under_shift") or 0.0))
        motivation_risk = self.extract_motivation_risk(match_intelligence=match_intelligence)
        motivation_bonus = 0.0
        if bool(motivation_risk.get("supports_upset")) and float(motivation_risk.get("score") or 0.0) >= 12.0:
            motivation_bonus = 0.006
        low_bucket_keys = [str(item) for item in (tg_cfg.get("low_bucket_keys") or ["0", "1", "2"])]
        high_bucket_targets = {
            str(key): float(value or 0.0)
            for key, value in (tg_cfg.get("high_bucket_targets") or {"3": 0.5, "4": 0.3, "5": 0.2}).items()
        }
        max_total_shift = float(tg_cfg.get("max_total_shift") or 0.06)
        direction = ""
        shift = 0.0
        if near_focus_line and under_prob is not None and over_prob is not None and under_prob >= over_prob:
            direction = "towards_high"
            shift = min(max_total_shift, base_over_shift + motivation_bonus)
        elif near_focus_line and under_prob is not None and over_prob is not None and over_prob > under_prob and base_under_shift > 0:
            direction = "towards_low"
            shift = min(max_total_shift * 0.6, base_under_shift)
        else:
            diag["reason"] = "review_total_goals_not_triggered"
            return total_goals, diag
        adjusted = dict(buckets)
        if direction == "towards_high":
            source_total = sum(max(0.0, adjusted.get(key, 0.0)) for key in low_bucket_keys)
            actual_shift = min(shift, source_total * 0.35)
            if actual_shift <= 0:
                diag["reason"] = "no_low_bucket_mass"
                return total_goals, diag
            for key in low_bucket_keys:
                source_value = max(0.0, adjusted.get(key, 0.0))
                take = actual_shift * (source_value / source_total) if source_total > 0 else 0.0
                adjusted[key] = max(0.0, source_value - take)
            target_weight_total = sum(max(0.0, value) for value in high_bucket_targets.values()) or 1.0
            for key, weight in high_bucket_targets.items():
                adjusted[key] = max(0.0, adjusted.get(key, 0.0)) + actual_shift * (max(0.0, weight) / target_weight_total)
            diag["signals"].append("review-total-goals-reduce-low-bias")
        else:
            high_keys = [key for key in high_bucket_targets.keys() if key in adjusted]
            source_total = sum(max(0.0, adjusted.get(key, 0.0)) for key in high_keys)
            actual_shift = min(shift, source_total * 0.3)
            if actual_shift <= 0:
                diag["reason"] = "no_high_bucket_mass"
                return total_goals, diag
            for key in high_keys:
                source_value = max(0.0, adjusted.get(key, 0.0))
                take = actual_shift * (source_value / source_total) if source_total > 0 else 0.0
                adjusted[key] = max(0.0, source_value - take)
            low_targets = {"1": 0.5, "2": 0.35, "0": 0.15}
            for key, weight in low_targets.items():
                adjusted[key] = max(0.0, adjusted.get(key, 0.0)) + actual_shift * weight
            diag["signals"].append("review-total-goals-under-protection")
        total_mass = sum(adjusted.values())
        if total_mass > 0:
            for key in list(adjusted.keys()):
                adjusted[key] = adjusted[key] / total_mass
        top_totals = sorted(((key, value) for key, value in adjusted.items()), key=lambda item: item[1], reverse=True)[:3]
        result = dict(total_goals)
        result["buckets"] = {key: round(float(value), 6) for key, value in adjusted.items()}
        result["top_totals"] = [{"total": key, "prob": round(float(value), 4)} for key, value in top_totals]
        diag.update(
            {
                "applied": True,
                "reason": direction,
                "line": round(line, 3) if isinstance(line, float) else None,
                "shift": round(shift, 4),
                "near_focus_line": near_focus_line,
            }
        )
        return result, diag
