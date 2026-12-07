from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from runtime.code_version import require_current_code, verified_prediction

from domain.betting_decision import apply_betting_decision
from domain.adjustment_ledger import AdjustmentLedger
from domain.constants import SOT_BACKED_LEAGUE_CODES
from domain.lineup_quality import assess_lineup, lineup_reference_time
from domain.market_quality import assess_full_real_market, enforce_full_real_market_gate
from domain.model_validation import build_model_evaluation
from domain.prediction_evidence import BEIJING
from domain.selection_policy import apply_selection_policy
from domain.upset_alert import build_important_upset_alert

# 轻量链路的 Agent 角色集合与正式主链（EnhancedPredictor）保持一致，使 14 场混合期次里
# 五大联赛场与轻量联赛场共享同一份精算师身份口径。
_LIGHTWEIGHT_AGENT_ROLES = ["data_collector", "match_analyzer", "odds_analyzer"]


def _build_lightweight_runtime_profile() -> Dict[str, Any]:
    """构造轻量预测的 runtime_profile：接入统一精算师 persona + 六维口径，并保留轻量模式标记。

    背景：轻量链路（英冠/瑞超/各国杯赛等非目录化联赛）此前只输出 {"mode":
    "lightweight_market_snapshot"}，缺 persona/agent_roles/dimension_schema_version，导致同一
    期 14 场里五大联赛场带精算师身份、轻量场不带，身份口径分裂，且归档快照过不了
    result_manager_archive 的结构校验（会触发无谓补写）。

    做法：复用全链路统一实现 agent_runtime_registry.build_runtime_profile_safe（内含 persona
    文档不可读时的结构合法兜底），再合并轻量 mode 标记（保留下游对轻量模式的识别）。persona
    仅为元数据快照，不参与任何预测数值计算，零回归。registry 位于项目根（europe_leagues 的
    上一级），懒加载并临时补 sys.path，兼容独立导入。
    """
    marker = {"mode": "lightweight_market_snapshot"}
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if project_root not in sys.path:
        sys.path.insert(0, project_root)
    try:
        from agent_runtime_registry import build_runtime_profile_safe

        return {**marker, **build_runtime_profile_safe(_LIGHTWEIGHT_AGENT_ROLES)}
    except Exception:
        # registry 完全不可导入时的最后兜底：仍产出结构合法、含精算师 persona 的 profile。
        return {
            **marker,
            "persona": {
                "persona_key": "football_actuary",
                "dimension_schema_version": "standard-six-v1",
            },
            "agent_roles": list(_LIGHTWEIGHT_AGENT_ROLES),
            "dimensions": [],
            "dimension_schema_version": "standard-six-v1",
        }


COMMON_RUNTIME_LEAGUE_CODES = {
    "世界杯": "world_cup",
    "英冠": "championship",
    "德乙": "bundesliga_2",
    "法乙": "ligue_2",
    "挪超": "eliteserien",
    "葡超": "primeira_liga",
    "瑞超": "allsvenskan",
    "沙特联": "saudi_pro_league",
    "瑞典甲": "sweden_superettan",
}

# 这些联赛有目录化 SoT 主归档（teams_*.md），预测应写回正式归档而非只进滚动记忆。
# 白名单单一事实来源在 domain/constants.py，此处从那里导入（见上方 import）。


def _normalize_team_text(name: str) -> str:
    text = str(name or "").strip().replace(" ", "")
    for suffix in ("足球俱乐部", "俱乐部", "足球", "队", "FC", "fc"):
        if text.endswith(suffix) and len(text) > len(suffix):
            text = text[: -len(suffix)]
    return text


def _safe_float(value: Any) -> Optional[float]:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except Exception:
        return None


def _normalize_triplet(home: float, draw: float, away: float) -> Dict[str, float]:
    total = max(home + draw + away, 1e-9)
    return {
        "home_win": home / total,
        "draw": draw / total,
        "away_win": away / total,
    }


def _normalized_implied_probs(home_odds: Any, draw_odds: Any, away_odds: Any) -> Dict[str, float]:
    home = _safe_float(home_odds)
    draw = _safe_float(draw_odds)
    away = _safe_float(away_odds)
    if not home or not draw or not away or min(home, draw, away) <= 1.0:
        return {"home_win": 0.3334, "draw": 0.3333, "away_win": 0.3333}
    return _normalize_triplet(1.0 / home, 1.0 / draw, 1.0 / away)


def _league_code_from_name(league_name: str, explicit_code: str = "") -> str:
    code = str(explicit_code or "").strip()
    if code:
        return code
    text = str(league_name or "").strip()
    return COMMON_RUNTIME_LEAGUE_CODES.get(text, "runtime_only")


def _label_probs(probabilities: Dict[str, float]) -> Dict[str, float]:
    return {
        "主胜": float(probabilities.get("home_win") or 0.0),
        "平局": float(probabilities.get("draw") or 0.0),
        "客胜": float(probabilities.get("away_win") or 0.0),
    }


def _apply_handicap_adjustment(
    probabilities: Dict[str, float],
    handicap_value: Optional[float],
    home_water: Optional[float],
    away_water: Optional[float],
    risk_summary: Optional[Dict[str, Any]] = None,
) -> Dict[str, float]:
    home = float(probabilities.get("home_win") or 0.0)
    draw = float(probabilities.get("draw") or 0.0)
    away = float(probabilities.get("away_win") or 0.0)

    if handicap_value is None:
        return probabilities

    shift = 0.0
    if handicap_value <= -1.0:
        shift = 0.06
    elif handicap_value <= -0.75:
        shift = 0.045
    elif handicap_value <= -0.25:
        shift = 0.025
    elif handicap_value >= 1.0:
        shift = -0.06
    elif handicap_value >= 0.75:
        shift = -0.045
    elif handicap_value >= 0.25:
        shift = -0.025

    if shift > 0 and home_water is not None:
        if home_water <= 1.75:
            shift += 0.01
        elif home_water >= 2.05:
            shift -= 0.015
    elif shift < 0 and away_water is not None:
        if away_water <= 1.75:
            shift -= 0.01
        elif away_water >= 2.05:
            shift += 0.015

    risk_factors = [str(item) for item in ((risk_summary or {}).get("factors") or []) if str(item).strip()]
    shallow_home = handicap_value is not None and -0.35 <= float(handicap_value) <= 0.0
    shallow_away = handicap_value is not None and 0.0 <= float(handicap_value) <= 0.35
    draw_risk_signal = any("平" in item for item in risk_factors)
    away_risk_signal = any("客队不败" in item or "欧赔走弱主队" in item for item in risk_factors)
    home_risk_signal = any("主队" in item and "阻力" in item for item in risk_factors)
    protective_draw_shift = 0.0
    protective_away_shift = 0.0
    protective_home_shift = 0.0
    if shift > 0 and shallow_home:
        if home_water is not None and home_water >= 2.0:
            shift -= 0.012
            protective_draw_shift += 0.004
            protective_away_shift += 0.008
        if draw_risk_signal:
            shift -= 0.008
            protective_draw_shift += 0.008
        if away_risk_signal:
            shift -= 0.01
            protective_draw_shift += 0.004
            protective_away_shift += 0.01
    elif shift < 0 and shallow_away:
        if away_water is not None and away_water >= 2.0:
            shift += 0.012
            protective_draw_shift += 0.004
            protective_home_shift += 0.008
        if draw_risk_signal:
            shift += 0.008
            protective_draw_shift += 0.008
        if home_risk_signal:
            shift += 0.01
            protective_draw_shift += 0.004
            protective_home_shift += 0.01

    if abs(shift) < 1e-9 and protective_draw_shift <= 0 and protective_away_shift <= 0 and protective_home_shift <= 0:
        return probabilities

    if shift > 0:
        home += shift
        draw = max(draw - shift * 0.45, 0.02)
        away = max(away - shift * 0.55, 0.02)
    elif shift < 0:
        away += abs(shift)
        draw = max(draw - abs(shift) * 0.45, 0.02)
        home = max(home - abs(shift) * 0.55, 0.02)

    if protective_draw_shift > 0 or protective_away_shift > 0:
        available_home = max(0.0, home - 0.02)
        take = min(available_home, protective_draw_shift + protective_away_shift)
        if take > 0:
            scale = take / max(protective_draw_shift + protective_away_shift, 1e-9)
            home -= take
            draw += protective_draw_shift * scale
            away += protective_away_shift * scale
    if protective_draw_shift > 0 or protective_home_shift > 0:
        available_away = max(0.0, away - 0.02)
        take = min(available_away, protective_draw_shift + protective_home_shift)
        if take > 0:
            scale = take / max(protective_draw_shift + protective_home_shift, 1e-9)
            away -= take
            draw += protective_draw_shift * scale
            home += protective_home_shift * scale
    return _normalize_triplet(home, draw, away)


def _build_squad_context(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """从澳客 阵容 tab 提取首发身价、伤停人数与首发名单，形成数据面研判。

    非五大联赛球队没有目录化强度配置，无法走正式引擎的球队强度回溯，因此改用澳客
    实时抓到的 阵容 数据作为"近期状态/战术实力/伤病"的量化替身：
      - 首发身价差（home_starting_value_wan vs away_starting_value_wan）反映纸面实力/战术配置；
      - 伤停人数（injury_count）反映阵容完整度；
      - 首发名单（starting_xi）用于说明战术信息是否可得。
    返回一个 [-0.06, 0.06] 的主胜方向微调量与可读因子，供概率与备注融合。
    """
    lineup = dict(snapshot.get("阵容")) if isinstance(snapshot.get("阵容"), dict) else {}
    lineup.setdefault("match_id", str(snapshot.get("match_id") or ""))
    available = bool(lineup.get("found"))
    factors: List[str] = []
    result: Dict[str, Any] = {
        "available": available,
        "shift": 0.0,
        "factors": factors,
        "home_starting_value_wan": _safe_float(lineup.get("home_starting_value_wan")),
        "away_starting_value_wan": _safe_float(lineup.get("away_starting_value_wan")),
        "home_injury_count": lineup.get("home_injury_count"),
        "away_injury_count": lineup.get("away_injury_count"),
        "home_xi_count": len(lineup.get("home_starting_xi") or []) if isinstance(lineup.get("home_starting_xi"), list) else 0,
        "away_xi_count": len(lineup.get("away_starting_xi") or []) if isinstance(lineup.get("away_starting_xi"), list) else 0,
        "lineup_quality": assess_lineup(
            lineup, as_of_time=snapshot.get("as_of_time"), match_id=str(snapshot.get("match_id") or ""),
        ),
    }
    if not available:
        factors.append("阵容数据缺失，纯盘口驱动")
        return result

    if not result["lineup_quality"]["allowed"]:
        factors.append(f"阵容仅供观察，不参与调权：{result['lineup_quality']['reason']}")
        return result

    shift = 0.0
    home_val = result["home_starting_value_wan"]
    away_val = result["away_starting_value_wan"]
    if home_val and away_val and (home_val + away_val) > 0:
        ratio = (home_val - away_val) / (home_val + away_val)
        # 首发身价差映射到主胜方向的小幅修正，封顶 ±0.04，避免盖过盘口信号。
        value_shift = _clamp_signed(ratio * 0.08, 0.04)
        shift += value_shift
        if abs(ratio) >= 0.18:
            leader = "主队" if ratio > 0 else "客队"
            factors.append(f"{leader}首发身价明显占优({home_val:.0f}万 vs {away_val:.0f}万)")
        elif abs(ratio) >= 0.06:
            leader = "主队" if ratio > 0 else "客队"
            factors.append(f"{leader}首发身价略高")
        else:
            factors.append("两队首发身价接近")

    # 逐球员伤停（okooo 阵容页「预计伤停」）优先：非目录化联赛没有本地 roster，无法走正式
    # 引擎的位置感知折减，但阵容页给出的逐球员缺阵身价份额（缺阵身价/全队身价）本身就是
    # "实力损失"的量化替身——缺一名核心 vs 缺一名替补的权重天差地别，纯人数会把两者等同。
    # 排除"疑"(doubtful)：有出场概率，不计整场缺阵，与正式主链 _apply_injury_adjustment 口径一致。
    home_inj_players = lineup.get("home_injuries") if isinstance(lineup.get("home_injuries"), list) else []
    away_inj_players = lineup.get("away_injuries") if isinstance(lineup.get("away_injuries"), list) else []
    home_sq_val = _safe_float(lineup.get("home_squad_value_wan"))
    away_sq_val = _safe_float(lineup.get("away_squad_value_wan"))
    used_player_injuries = False
    if (home_inj_players or away_inj_players) and home_sq_val and away_sq_val and home_sq_val > 0 and away_sq_val > 0:
        home_abs_val, home_abs_cnt = _absent_injury_value(home_inj_players)
        away_abs_val, away_abs_cnt = _absent_injury_value(away_inj_players)
        home_share = _clamp(home_abs_val / home_sq_val, 0.0, 0.6)
        away_share = _clamp(away_abs_val / away_sq_val, 0.0, 0.6)
        result["home_injury_value_share"] = round(home_share, 4)
        result["away_injury_value_share"] = round(away_share, 4)
        result["home_injury_counted"] = home_abs_cnt
        result["away_injury_counted"] = away_abs_cnt
        # 客队缺阵身价份额更高 → 利好主队。份额差映射到主胜方向，封顶 ±0.035（比纯人数信号
        # 更可信，故上限略高于人数逻辑的 ±0.02，仍受末端总 shift ±0.06 约束）。
        share_diff = away_share - home_share
        shift += _clamp_signed(share_diff * 0.18, 0.035)
        used_player_injuries = True
        if abs(share_diff) >= 0.04:
            worse = "客队" if share_diff > 0 else "主队"
            factors.append(
                f"{worse}伤停实力损失更重(主{home_share * 100:.0f}%/客{away_share * 100:.0f}%身价缺阵)"
            )
        elif home_abs_cnt + away_abs_cnt > 0:
            factors.append(f"伤停身价缺阵(主{home_share * 100:.0f}%/客{away_share * 100:.0f}%)")

    if not used_player_injuries:
        # 无逐球员名单：退回原有人数差逻辑（零回归）。
        home_inj = _safe_float(result["home_injury_count"])
        away_inj = _safe_float(result["away_injury_count"])
        if home_inj is not None and away_inj is not None:
            inj_diff = away_inj - home_inj  # 客队伤停更多 → 利好主队
            inj_shift = _clamp_signed(inj_diff * 0.008, 0.02)
            shift += inj_shift
            if abs(inj_diff) >= 2:
                worse = "客队" if inj_diff > 0 else "主队"
                factors.append(f"{worse}伤停更多(主{int(home_inj)}/客{int(away_inj)})")
            elif home_inj + away_inj > 0:
                factors.append(f"伤停情况(主{int(home_inj)}/客{int(away_inj)})")

    result["shift"] = round(_clamp(shift, -0.06, 0.06), 4)
    if result["home_xi_count"] >= 11 and result["away_xi_count"] >= 11:
        factors.append("双方首发已出，战术信息可用")
    return result


def _apply_squad_adjustment(
    probabilities: Dict[str, float],
    squad_context: Dict[str, Any],
) -> Dict[str, float]:
    """把 阵容 数据面得出的主胜方向微调量融合进盘口隐含概率。"""
    if not squad_context.get("available"):
        return probabilities
    shift = float(squad_context.get("shift") or 0.0)
    if abs(shift) < 1e-9:
        return probabilities
    home = float(probabilities.get("home_win") or 0.0)
    draw = float(probabilities.get("draw") or 0.0)
    away = float(probabilities.get("away_win") or 0.0)
    if shift > 0:
        home += shift
        draw = max(draw - shift * 0.5, 0.02)
        away = max(away - shift * 0.5, 0.02)
    else:
        away += abs(shift)
        draw = max(draw - abs(shift) * 0.5, 0.02)
        home = max(home - abs(shift) * 0.5, 0.02)
    return _normalize_triplet(home, draw, away)


def _apply_value_divergence(
    probabilities: Dict[str, float],
    market_baseline: Dict[str, float],
    *,
    draw_odds: Optional[float],
    handicap_value: Optional[float],
    risk_summary: Optional[Dict[str, Any]] = None,
    squad_context: Optional[Dict[str, Any]] = None,
) -> tuple[Dict[str, float], List[str]]:
    """价值背离层：仅当出现真实胶着/低估信号时，才逆盘上调平局与冷门权重。

    盘口隐含概率天然把热门推到最大值，纯 argmax 会导致"全是正路"（几乎不出平局、
    冷门只在赔率已倾斜时才翻出）。本层用"模型/数据面 vs 盘口基线"的背离作为价值依据：
      - 平局价值：低平赔、浅盘（半球以内）、三盘口背离、风险层平局信号 → 上调平局；
      - 冷门价值：阵容数据面（首发身价/伤停）强烈反对盘口热门，或欧赔走弱主队 → 上调被低估一方。
    所有调整都有上限，避免把跟盘复读换成无脑逆盘。返回调整后概率与可读价值因子。
    """
    home = float(probabilities.get("home_win") or 0.0)
    draw = float(probabilities.get("draw") or 0.0)
    away = float(probabilities.get("away_win") or 0.0)
    factors: List[str] = []
    risk_factors = [str(item) for item in ((risk_summary or {}).get("factors") or []) if str(item).strip()]

    # --- 1) 平局价值：市场自身在暗示胶着 ---
    draw_boost = 0.0
    if draw_odds is not None and draw_odds > 1.0:
        if draw_odds <= 3.15:
            draw_boost += 0.032
            factors.append(f"平赔偏低({draw_odds:.2f})，上调平局权重")
        elif draw_odds <= 3.45:
            draw_boost += 0.018
    if handicap_value is not None and abs(handicap_value) <= 0.25:
        draw_boost += 0.022
        factors.append("浅盘胶着，平局容错提升")
    if any("平" in item for item in risk_factors):
        draw_boost += 0.018
    if any("背离" in item for item in risk_factors):
        draw_boost += 0.016
        factors.append("三盘口背离，冷平容错提升")
    draw_boost = min(draw_boost, 0.075)

    # --- 2) 冷门价值：数据面强烈反对盘口热门 ---
    upset_shift = 0.0  # >0 逆盘向主队, <0 逆盘向客队
    market_home = float(market_baseline.get("home_win") or 0.0)
    market_away = float(market_baseline.get("away_win") or 0.0)
    market_fav = "home" if market_home >= market_away else "away"
    squad_shift = float((squad_context or {}).get("shift") or 0.0) if (squad_context or {}).get("available") else 0.0
    if market_fav == "away" and squad_shift >= 0.03:
        upset_shift += min(squad_shift, 0.05)
        factors.append("盘口低估主队（数据面首发身价/伤停占优）")
    elif market_fav == "home" and squad_shift <= -0.03:
        upset_shift -= min(abs(squad_shift), 0.05)
        factors.append("盘口低估客队（数据面首发身价/伤停占优）")
    if any("欧赔走弱主队" in item or "客队不败" in item for item in risk_factors):
        upset_shift -= 0.02
        factors.append("欧赔走弱主队，客队不败价值上调")

    if draw_boost <= 0 and abs(upset_shift) < 1e-9:
        return probabilities, factors

    # 平局提升：按当前主客占比从两端抽取，保留最低概率保护。
    if draw_boost > 0:
        base = max(home + away, 1e-9)
        take_home = min(max(home - 0.02, 0.0), draw_boost * (home / base))
        take_away = min(max(away - 0.02, 0.0), draw_boost * (away / base))
        home -= take_home
        away -= take_away
        draw += take_home + take_away
    # 冷门方向：从盘口热门一端逆向让渡给被低估一方。
    if upset_shift > 0:
        take = min(max(away - 0.02, 0.0), upset_shift)
        away -= take
        home += take
    elif upset_shift < 0:
        take = min(max(home - 0.02, 0.0), abs(upset_shift))
        home -= take
        away += take

    return _normalize_triplet(home, draw, away), factors


def _clamp_signed(value: float, limit: float) -> float:
    return max(-abs(limit), min(abs(limit), value))


def _absent_injury_value(injuries: Any) -> tuple[float, int]:
    """累计一份 okooo「预计伤停」逐球员名单的缺阵身价（万）与计入人数。

    - 排除 status='doubtful'（疑似出场，不计整场缺阵），与正式主链
      team_strength._apply_injury_adjustment 的口径保持一致；
    - 其余（injured/suspended 及无 status 的旧格式）按 value_wan 累加，缺失身价按 0 计。
    """
    total = 0.0
    count = 0
    if not isinstance(injuries, list):
        return total, count
    for item in injuries:
        if not isinstance(item, dict):
            continue
        if str(item.get("status") or "").strip() == "doubtful":
            continue
        value = _safe_float(item.get("value_wan"))
        total += value if value and value > 0 else 0.0
        count += 1
    return total, count


def _build_over_under(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    from domain.market_water import normalize_market_water
    snapshot = normalize_market_water(snapshot)
    market = snapshot.get("大小球") if isinstance(snapshot.get("大小球"), dict) else {}
    final_bucket = market.get("final") if isinstance(market.get("final"), dict) else {}
    over = _safe_float(final_bucket.get("over"))
    under = _safe_float(final_bucket.get("under"))
    line = _safe_float(final_bucket.get("line"))
    if not over or not under or line is None or over <= 1.0 or under <= 1.0:
        return {"available": False, "reason": "missing_real_market_line"}
    normalized = _normalize_triplet(1.0 / over, 0.0, 1.0 / under)
    return {
        "available": True,
        "line": line,
        "over": normalized["home_win"],
        "under": normalized["away_win"],
        "probability_semantics": "price_implied_weight",
        "calibrated": False,
        "ou_neutral": abs(normalized["home_win"] - normalized["away_win"]) <= 1e-12,
        "neutral_reason": "equal_price_weights" if abs(over - under) <= 1e-12 else "",
        "line_source": "snapshot_final",
        "market": {"final": {"over": over, "under": under, "line": line}},
    }


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def _parse_score(score: str) -> tuple[int, int]:
    home, away = score.split("-", 1)
    return int(home), int(away)


def _build_score_context(
    *,
    probabilities: Dict[str, float],
    prediction: str,
    handicap_value: Optional[float],
    home_water: Optional[float],
    away_water: Optional[float],
    ou_line: Optional[float],
    over_prob: Optional[float],
    under_prob: Optional[float],
) -> Dict[str, float]:
    line = float(ou_line) if isinstance(ou_line, (int, float)) else 2.5
    home_prob = float(probabilities.get("home_win") or 0.0)
    draw_prob = float(probabilities.get("draw") or 0.0)
    away_prob = float(probabilities.get("away_win") or 0.0)
    over = float(over_prob if isinstance(over_prob, (int, float)) else 0.5)
    under = float(under_prob if isinstance(under_prob, (int, float)) else 0.5)
    handicap = float(handicap_value) if isinstance(handicap_value, (int, float)) else 0.0
    favorite_prob = home_prob if prediction == "主胜" else away_prob if prediction == "客胜" else draw_prob
    underdog_prob = away_prob if prediction == "主胜" else home_prob if prediction == "客胜" else max(home_prob, away_prob)
    probability_gap = favorite_prob - underdog_prob

    margin_target = 0.0
    if prediction == "主胜":
        margin_target = 0.95 + max(0.0, abs(min(handicap, 0.0))) * 0.85 + probability_gap * 2.0
        if home_water is not None:
            if home_water <= 1.8:
                margin_target += 0.18
            elif home_water >= 2.02:
                margin_target -= 0.16
    elif prediction == "客胜":
        margin_target = 0.95 + max(0.0, max(handicap, 0.0)) * 0.85 + probability_gap * 2.0
        if away_water is not None:
            if away_water <= 1.8:
                margin_target += 0.18
            elif away_water >= 2.02:
                margin_target -= 0.16
    else:
        margin_target = 0.0

    total_target = line
    total_target += (over - under) * 0.7
    if prediction == "平局":
        total_target -= min(0.45, draw_prob * 0.4)
    elif abs(probability_gap) >= 0.16:
        total_target += 0.18

    clean_sheet_bias = 0.0
    if prediction == "主胜":
        clean_sheet_bias = (under - over) * 0.85 + max(0.0, home_prob - away_prob) * 0.4
    elif prediction == "客胜":
        clean_sheet_bias = (under - over) * 0.85 + max(0.0, away_prob - home_prob) * 0.4
    else:
        clean_sheet_bias = (under - over) * 0.5

    return {
        "line": line,
        "home_prob": home_prob,
        "draw_prob": draw_prob,
        "away_prob": away_prob,
        "over_prob": over,
        "under_prob": under,
        "margin_target": margin_target,
        "total_target": total_target,
        "clean_sheet_bias": clean_sheet_bias,
        "probability_gap": probability_gap,
    }


def _candidate_scores_for_prediction(prediction: str, line: float) -> List[str]:
    if prediction == "主胜":
        base = ["1-0", "2-0", "2-1", "3-0", "3-1", "1-1", "0-0", "1-2"]
        if line >= 2.75:
            base = ["2-1", "2-0", "3-1", "1-0", "3-0", "1-1", "2-2", "1-2"]
        elif line <= 2.25:
            base = ["1-0", "2-0", "1-1", "2-1", "0-0", "3-0", "0-1", "1-2"]
        return base
    if prediction == "客胜":
        base = ["0-1", "0-2", "1-2", "0-3", "1-3", "1-1", "0-0", "2-1"]
        if line >= 2.75:
            base = ["1-2", "0-2", "1-3", "0-1", "0-3", "1-1", "2-2", "2-1"]
        elif line <= 2.25:
            base = ["0-1", "0-2", "1-1", "1-2", "0-0", "0-3", "1-0", "2-1"]
        return base
    if line >= 2.75:
        return ["1-1", "2-2", "1-2", "2-1", "0-0", "0-1", "1-0"]
    if line <= 2.25:
        return ["0-0", "1-1", "1-0", "0-1", "2-0", "0-2", "2-2"]
    return ["1-1", "0-0", "1-0", "0-1", "2-1", "1-2", "2-2"]


def _score_candidate(score: str, prediction: str, context: Dict[str, float]) -> float:
    home_goals, away_goals = _parse_score(score)
    total_goals = home_goals + away_goals
    margin = home_goals - away_goals
    line = context["line"]
    total_target = context["total_target"]
    margin_target = context["margin_target"]
    clean_sheet_bias = context["clean_sheet_bias"]
    draw_prob = context["draw_prob"]
    over_prob = context["over_prob"]
    under_prob = context["under_prob"]

    if prediction == "主胜" and margin <= 0:
        return -999.0
    if prediction == "客胜" and margin >= 0:
        return -999.0
    if prediction == "平局" and margin != 0:
        return -999.0

    score_value = 1.0
    score_value -= abs(total_goals - total_target) * 0.85

    if prediction == "平局":
        draw_total_target = 1.1 + _clamp(line - 2.25, -0.4, 0.7) + (over_prob - under_prob) * 0.45
        score_value -= abs(total_goals - draw_total_target) * 0.65
        if score == "1-1":
            score_value += 0.25 + draw_prob * 0.15
        if score == "0-0":
            score_value += max(0.0, under_prob - 0.5) * 0.45
        if score == "2-2":
            score_value += max(0.0, over_prob - 0.5) * 0.4
        return score_value

    directional_margin = margin if prediction == "主胜" else -margin
    score_value -= abs(directional_margin - margin_target) * 0.75

    clean_sheet = (home_goals == 0 or away_goals == 0)
    if clean_sheet:
        score_value += clean_sheet_bias * 0.45
    else:
        score_value -= clean_sheet_bias * 0.2

    if prediction == "主胜":
        if score in ("1-0", "2-0") and under_prob >= over_prob:
            score_value += 0.14
        if score in ("2-1", "3-1") and over_prob > under_prob:
            score_value += 0.16
        if margin >= 2 and margin_target < 1.35:
            score_value -= 0.15
        if total_goals >= 4 and line <= 2.5:
            score_value -= 0.16
    else:
        if score in ("0-1", "0-2") and under_prob >= over_prob:
            score_value += 0.14
        if score in ("1-2", "1-3") and over_prob > under_prob:
            score_value += 0.16
        if directional_margin >= 2 and margin_target < 1.35:
            score_value -= 0.15
        if total_goals >= 4 and line <= 2.5:
            score_value -= 0.16

    return score_value


def _apply_under_three_score_penalty(
    ranked_scores: List[tuple[str, float]],
    line: float,
    over_prob: Optional[float],
    under_prob: Optional[float],
) -> tuple[List[tuple[str, float]], Dict[str, Any]]:
    diag: Dict[str, Any] = {
        "applied": False,
        "reason": "guard_not_triggered",
        "line": round(float(line), 4),
        "over": _safe_float(over_prob),
        "under": _safe_float(under_prob),
        "penalties": {},
    }
    over = _safe_float(over_prob)
    under = _safe_float(under_prob)
    if float(line) > 3.0 or over is None or under is None or under <= over:
        diag["reason"] = "not_under_three"
        return ranked_scores, diag

    if float(line) <= 2.5:
        factors = {"3-1": 0.64, "2-2": 0.74}
        diag["line_bucket"] = "<=2.5"
    elif float(line) <= 2.75:
        factors = {"3-1": 0.72, "2-2": 0.8}
        diag["line_bucket"] = "<=2.75"
    else:
        factors = {"3-1": 0.72, "2-2": 0.86}
        diag["line_bucket"] = "<=3.0"
    adjusted = dict(ranked_scores)
    penalties: Dict[str, float] = {}
    diag["factors"] = factors
    for score, factor in factors.items():
        if score not in adjusted:
            continue
        original = float(adjusted[score])
        if original <= 0:
            continue
        adjusted[score] = original * factor
        penalties[score] = round(original - adjusted[score], 6)
    reranked = sorted(adjusted.items(), key=lambda item: item[1], reverse=True)
    if penalties:
        diag["applied"] = True
        diag["reason"] = "under_three_score_penalty"
        diag["signals"] = ["under3-score-consistency-guard"]
        diag["penalties"] = penalties
    else:
        diag["reason"] = "target_scores_missing"
    return reranked, diag


def _pick_top_scores(
    prediction: str,
    *,
    probabilities: Dict[str, float],
    handicap_value: Optional[float],
    home_water: Optional[float],
    away_water: Optional[float],
    ou_line: Optional[float],
    over_prob: Optional[float],
    under_prob: Optional[float],
    risk_summary: Optional[Dict[str, Any]] = None,
    include_diag: bool = False,
) -> Any:
    line = float(ou_line) if isinstance(ou_line, (int, float)) else 2.5
    context = _build_score_context(
        probabilities=probabilities,
        prediction=prediction,
        handicap_value=handicap_value,
        home_water=home_water,
        away_water=away_water,
        ou_line=line,
        over_prob=over_prob,
        under_prob=under_prob,
    )
    ranked_scores = sorted(
        (
            (score, _score_candidate(score, prediction, context))
            for score in _candidate_scores_for_prediction(prediction, line)
        ),
        key=lambda item: item[1],
        reverse=True,
    )
    risk_factors = [str(item) for item in ((risk_summary or {}).get("factors") or []) if str(item).strip()]
    probability_gap = abs(float(probabilities.get("home_win") or 0.0) - float(probabilities.get("away_win") or 0.0))
    fragile_home_guard = bool(
        prediction == "主胜"
        and sum(
            int(flag)
            for flag in (
                handicap_value is not None and -0.35 <= float(handicap_value) <= 0.0,
                probability_gap <= 0.16,
                over_prob is not None and under_prob is not None and float(over_prob) >= float(under_prob) - 0.03,
                any("平" in item for item in risk_factors),
                any("客队不败" in item or "欧赔走弱主队" in item for item in risk_factors),
            )
        ) >= 2
    )
    if fragile_home_guard:
        adjusted_scores = dict(ranked_scores)
        for score, factor in {"1-0": 0.78, "2-0": 0.88, "2-1": 1.12, "1-1": 1.1, "1-2": 1.08}.items():
            if score in adjusted_scores:
                adjusted_scores[score] *= factor
        if under_prob is not None and over_prob is not None and float(under_prob) - float(over_prob) >= 0.06:
            for score, factor in {"1-0": 1.06, "1-1": 1.03, "1-2": 0.92}.items():
                if score in adjusted_scores:
                    adjusted_scores[score] *= factor
        ranked_scores = sorted(adjusted_scores.items(), key=lambda item: item[1], reverse=True)
    ranked_scores, score_guard_diag = _apply_under_three_score_penalty(
        ranked_scores,
        line,
        over_prob,
        under_prob,
    )
    ranked_scores = ranked_scores[:3]
    results: List[List[Any]] = []
    for score, _value in ranked_scores:
        # 模板评分仅用于排序，不能冒充比分事件概率。
        results.append([score, None])
    if include_diag:
        if fragile_home_guard:
            score_guard_diag = dict(score_guard_diag)
            score_guard_diag.setdefault("signals", [])
            score_guard_diag["signals"] = list(dict.fromkeys([*score_guard_diag.get("signals", []), "lightweight-fragile-home-template-rebalance"]))
        return results, score_guard_diag
    return results


def _favorite_from_probs(probabilities: Dict[str, float]) -> str:
    ranked = sorted(_label_probs(probabilities).items(), key=lambda item: item[1], reverse=True)
    return ranked[0][0] if ranked else "平局"


def _build_risk_summary(
    snapshot: Dict[str, Any],
    probabilities: Dict[str, float],
) -> Dict[str, Any]:
    signals: List[str] = []
    euro = snapshot.get("欧赔") if isinstance(snapshot.get("欧赔"), dict) else {}
    asian = snapshot.get("亚值") if isinstance(snapshot.get("亚值"), dict) else {}
    totals = snapshot.get("大小球") if isinstance(snapshot.get("大小球"), dict) else {}

    euro_initial = euro.get("initial") if isinstance(euro.get("initial"), dict) else {}
    euro_final = euro.get("final") if isinstance(euro.get("final"), dict) else {}
    asian_initial = asian.get("initial") if isinstance(asian.get("initial"), dict) else {}
    asian_final = asian.get("final") if isinstance(asian.get("final"), dict) else {}
    totals_initial = totals.get("initial") if isinstance(totals.get("initial"), dict) else {}
    totals_final = totals.get("final") if isinstance(totals.get("final"), dict) else {}

    home_initial = _safe_float(euro_initial.get("home"))
    away_initial = _safe_float(euro_initial.get("away"))
    home_final = _safe_float(euro_final.get("home"))
    away_final = _safe_float(euro_final.get("away"))
    draw_final = _safe_float(euro_final.get("draw"))
    asian_init_line = _safe_float(asian_initial.get("handicap_value"))
    asian_final_line = _safe_float(asian_final.get("handicap_value"))
    home_water = _safe_float(asian_final.get("home_water"))
    away_water = _safe_float(asian_final.get("away_water"))
    totals_init_line = _safe_float(totals_initial.get("line"))
    totals_final_line = _safe_float(totals_final.get("line"))

    predicted = _favorite_from_probs(probabilities)
    asian_favorite = "平局"
    if asian_final_line is not None:
        if asian_final_line < 0:
            asian_favorite = "主胜"
        elif asian_final_line > 0:
            asian_favorite = "客胜"

    if predicted != asian_favorite and asian_favorite != "平局":
        signals.append("三盘口背离，提升平局与冷门容错")

    if asian_init_line is not None and asian_final_line is not None and abs(asian_final_line) < abs(asian_init_line):
        signals.append("盘口退盘，热门方向稳定性下降")

    if asian_init_line is not None and asian_final_line is not None and abs(asian_final_line) > abs(asian_init_line):
        if asian_final_line < 0 and home_water is not None and home_water >= 2.0:
            signals.append("升盘配高水，主队穿盘阻力偏大")
        elif asian_final_line > 0 and away_water is not None and away_water >= 2.0:
            signals.append("升盘配高水，客队穿盘阻力偏大")

    if home_initial and away_initial and home_final and away_final:
        if home_final > home_initial and away_final < away_initial:
            signals.append("欧赔走弱主队，防平或客队不败")
        elif home_final < home_initial and away_final > away_initial:
            signals.append("欧赔强化主队，但需防热度集中")

    if draw_final is not None and draw_final <= 3.15:
        signals.append("平赔偏低，需保留平局容错")

    if totals_init_line is not None and totals_final_line is not None and totals_final_line < totals_init_line:
        signals.append("进球线下修，比赛更偏低比分")

    ranked = sorted(_label_probs(probabilities).values(), reverse=True)
    top = ranked[0] if ranked else 0.34
    second = ranked[1] if len(ranked) > 1 else 0.33
    gap = top - second
    index = min(85, int(round(max(8.0, len(signals) * 14 + max(0.0, 0.12 - gap) * 220))))
    level = "低"
    if index >= 55:
        level = "高"
    elif index >= 28:
        level = "中"
    return {"level": level, "index": index, "factors": signals[:3]}


def build_lightweight_prediction_result(
    *,
    snapshot: Dict[str, Any],
    league_name: str,
    league_code: str = "",
    home_team: str,
    away_team: str,
    match_date: str,
    match_time: str = "",
    match_id: str = "",
    base_dir: str = "",
    defer_publication: bool = False,
    issue_market_trial: bool = False,
) -> Dict[str, Any]:
    from datetime import datetime
    from storage.archive import PredictionArchiveStore

    generated_at = datetime.now(BEIJING).isoformat()
    quality_gate = assess_full_real_market(snapshot)
    if not quality_gate["passed"]:
        result = {
            "match_id": match_id, "home_team": home_team, "away_team": away_team,
            "league_code": _league_code_from_name(league_name, league_code),
            "league_name": league_name, "match_date": match_date, "match_time": match_time,
            "timestamp": generated_at, "market_snapshot": snapshot,
        }
        enforce_full_real_market_gate(result, market_snapshot=snapshot)
        apply_selection_policy(result)
        apply_betting_decision(result, base_dir=base_dir or None)
        return result
    euro = snapshot.get("欧赔") if isinstance(snapshot.get("欧赔"), dict) else {}
    asian = snapshot.get("亚值") if isinstance(snapshot.get("亚值"), dict) else {}
    euro_final = euro.get("final") if isinstance(euro.get("final"), dict) else {}
    asian_final = asian.get("final") if isinstance(asian.get("final"), dict) else {}

    probabilities = _normalized_implied_probs(
        euro_final.get("home"),
        euro_final.get("draw"),
        euro_final.get("away"),
    )
    market_baseline = dict(probabilities)  # 盘口隐含基线，作为价值背离层的对照。
    league_code = _league_code_from_name(league_name, league_code)
    evaluation = build_model_evaluation(
        PredictionArchiveStore(base_dir or None).load(), before_date=match_date,
    )
    stage_evidence = (evaluation["by_league"].get(league_code) or {}).get("lightweight_stages") or {}
    ledger = AdjustmentLedger(market_baseline, migration_budget=0.10)
    entries = []

    def apply_stage(stage, candidate, source_group):
        evidence = stage_evidence.get(stage) or {"enabled": False, "reason": "insufficient_certified_evidence"}
        before = dict(ledger.current)
        if evidence.get("enabled"):
            applied, entry = ledger.apply(stage=stage, candidate=candidate, source_group=source_group)
        else:
            applied = before
            entry = {
                "stage": stage, "source_group": source_group, "before": before,
                "candidate": candidate, "after": before, "accepted": False,
                "reason": evidence["reason"],
            }
        entry["validation"] = evidence
        entries.append(entry)
        return applied

    preliminary_risk = _build_risk_summary(snapshot, probabilities)
    candidate = _apply_handicap_adjustment(
        probabilities,
        _safe_float(asian_final.get("handicap_value")),
        _safe_float(asian_final.get("home_water")),
        _safe_float(asian_final.get("away_water")),
        risk_summary=preliminary_risk,
    )
    probabilities = apply_stage("handicap", candidate, "market_snapshot")
    squad_context = _build_squad_context({
        **snapshot, "as_of_time": lineup_reference_time(match_date, snapshot.get("as_of_time")),
    })
    candidate = _apply_squad_adjustment(probabilities, squad_context)
    probabilities = apply_stage("squad", candidate, "confirmed_lineup")
    # 价值背离层：在跟盘基线之上，仅当出现真实胶着/低估信号时才逆盘上调平局与冷门，
    # 纠正纯 argmax 导致的"全是正路"。
    candidate, value_factors = _apply_value_divergence(
        probabilities,
        market_baseline,
        draw_odds=_safe_float(euro_final.get("draw")),
        handicap_value=_safe_float(asian_final.get("handicap_value")),
        risk_summary=preliminary_risk,
        squad_context=None,
    )
    probabilities = apply_stage("value_divergence", candidate, "market_snapshot")
    # Paired-price evidence has its own prior-day competition gate, independent
    # of the older stage certificate; retain the shared probability budget.
    from domain.paired_odds import evaluate as evaluate_paired, record_actual as record_paired_actual
    from storage.frozen_inputs import snapshot_state
    paired_as_of = (snapshot_state() or {}).get("run_as_of") or generated_at
    paired_probabilities, paired_diagnostic = evaluate_paired(
        base_dir or str(Path(__file__).resolve().parents[1]), probabilities,
        {**snapshot, "league_name": league_name}, league_code, match_date, paired_as_of)
    if paired_diagnostic.get("applied"):
        probabilities, entry = ledger.apply(
            stage="paired_odds", candidate=paired_probabilities,
            source_group="paired_company_price_prior_residual")
        entries.append(entry)
        paired_diagnostic["adjustment_ledger"] = entry
        record_paired_actual(paired_diagnostic, probabilities, accepted=bool(entry["accepted"]))
        if not entry["accepted"]:
            paired_diagnostic["reason"] = entry["reason"]
            paired_diagnostic["strategy"] = "账本未接受调权，维持原概率与保护策略"
    from domain.trial_review_learning import evaluate as evaluate_review, bounded_prior_shift
    review_probabilities, review_diagnostic = evaluate_review(
        base_dir or str(Path(__file__).resolve().parents[1]), probabilities,
        league_code=league_code, league_name=league_name, match_date=match_date,
        as_of_time=paired_as_of, match_id=match_id, enabled=issue_market_trial)
    if review_diagnostic["applied"]:
        before_review_draw = probabilities["draw"]
        before_review_home = probabilities["home_win"]
        probabilities, entry = ledger.apply(
            stage="trial_review_draw", candidate=review_probabilities,
            source_group="prior_day_verified_trial_result", allow_flip=False,
            evidence=[r["record_id"] for r in review_diagnostic["case_references"]])
        entries.append(entry)
        review_diagnostic["adjustment_ledger"] = entry
        review_diagnostic["actual_draw_shift"] = probabilities["draw"] - before_review_draw
        review_diagnostic["actual_home_shift"] = probabilities["home_win"] - before_review_home
    label_probs = _label_probs(probabilities)
    prediction = max(label_probs.items(), key=lambda item: item[1])[0]
    confidence = float(label_probs.get(prediction) or 0.0)

    over_under = _build_over_under(snapshot)
    raw_over_price_weight = over_under.get("over")
    if review_diagnostic["applied"] and over_under.get("available"):
        original = over_under["over"]
        adjusted = original + bounded_prior_shift(
            original, review_diagnostic["requested_over_weight_shift"], minimum=.05, maximum=.95)
        review_diagnostic.update(raw_over_price_weight=original, adjusted_over_stake_weight=adjusted,
                                 actual_over_weight_shift=adjusted - original)
        over_under.update(
            over=adjusted, under=1 - adjusted,
            market_price_weights={"over": original, "under": 1 - original},
            probability_semantics="review_adjusted_stake_weight",
            review_learning=review_diagnostic)
    if issue_market_trial:
        from domain.trial_validation import apply_totals_observation_gate
        apply_totals_observation_gate(over_under)
    ou_line = over_under.get("line") if over_under.get("available") else None
    over_prob = over_under.get("over") if over_under.get("available") else None
    risk = _build_risk_summary(snapshot, probabilities)
    from domain.lightweight_score_projection import SCHEMA, project_lightweight_scores, score_protection
    try:
        score_projection = project_lightweight_scores(
            probabilities, ou_line, over_prob, league_code=league_code,
            pace_mixture=(review_diagnostic.get("calibration") or {}).get("pace_mixture", 0.0))
        if review_diagnostic["applied"]:
            score_projection["review_learning"] = review_diagnostic
            score_projection["totals_fit"]["raw_target_over_price_weight"] = (
                review_diagnostic["raw_over_price_weight"])
        top_scores = [list(item) for item in score_projection["global_top3"]]
        score_status = "complete"
    except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
        # A score fit failure must be visible, never filled with old templates.
        score_projection = {"schema": SCHEMA, "error": str(exc),
                            "calibrated": False, "production_qualified": False}
        top_scores, score_status = [], "unavailable"
    league_code = _league_code_from_name(league_name, league_code)
    is_sot_backed = league_code in SOT_BACKED_LEAGUE_CODES

    result = {
        "league_code": league_code,
        "league_name": league_name,
        "home_team": home_team,
        "away_team": away_team,
        "match_date": match_date,
        "match_time": match_time,
        "match_id": str(match_id or snapshot.get("match_id") or "").strip(),
        "timestamp": generated_at,
        "as_of_time": generated_at,
        "market_quality_gate": quality_gate,
        "external_match_id": str(match_id or snapshot.get("match_id") or "").strip(),
        "storage_mode": "league_sot" if is_sot_backed else "runtime_only",
        "prediction": prediction,
        "predicted_winner": {"主胜": "home", "平局": "draw", "客胜": "away"}.get(prediction, "draw"),
        "confidence": confidence,
        "final_probabilities": probabilities,
        "all_probabilities": label_probs,
        "top_scores": top_scores,
        "score_probability_semantics": score_projection["schema"],
        "score_projection": score_projection,
        "score_projection_status": score_status,
        "predicted_scores": [item[0] for item in top_scores],
        "over_under": over_under,
        "score_rerank_guard": {"applied": False, "reason": "global_joint_distribution"},
        "market_snapshot": {
            **{key: snapshot[key] for key in (
                "captured_at", "identity_verified", "match_id", "home_team", "away_team",
                "match_date", "match_time", "source", "evidence_schema")
               if key in snapshot},
            "欧赔": snapshot.get("欧赔") or {},
            "亚值": snapshot.get("亚值") or {},
            "大小球": snapshot.get("大小球") or {},
            "凯利": snapshot.get("凯利") or {},
        },
        "squad_context": squad_context,
        "value_divergence": {"factors": value_factors},
        "paired_odds_adjustment": paired_diagnostic,
        "review_learning": review_diagnostic,
        "lightweight_adjustment_audit": {
            "schema_version": 1, "cutoff_exclusive": match_date, "baseline": market_baseline,
            "entries": entries, "final": probabilities,
            "note": "未通过本联赛赛前样本验证的修正仅作观察，不迁移正式概率",
        },
        "upset_potential": risk,
        "retrieved_memory_explanation": (
            "轻量模式：基于澳客欧赔、亚值与大小球快照生成单场预测记录，写入滚动记忆并归档到正式联赛主归档（teams_*.md）。"
            if is_sot_backed
            else "轻量模式：融合澳客欧赔/亚盘/大小球盘口与阵容首发身价、伤停数据（近期状态/战术/伤病）生成单场预测，仅写入滚动记忆，不进入正式联赛主归档。"
        ),
        "runtime_profile": _build_lightweight_runtime_profile(),
    }
    if issue_market_trial:
        from domain.selection_policy import POST_REVIEW_TRIAL_PROFILE
        result.update(issue_mode="market_trial", production_qualified=False,
                      selection_risk_profile=POST_REVIEW_TRIAL_PROFILE)
        from domain.trial_validation import freeze_validation_variants
        if score_status == "complete":
            try:
                result["trial_validation"] = freeze_validation_variants(
                    market_baseline, raw_over_price_weight, probabilities, score_projection,
                    league_code=league_code, line=ou_line)
            except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
                # Shadow failure cannot replace or invalidate the main projection.
                result["trial_validation"] = {
                    "status": "unavailable", "reason": str(exc),
                    "production_qualified": False, "validated_improvement": False}
        if review_diagnostic["applied"]:
            result["retrieved_memory_explanation"] = (
                f"同赛事前日已核验复盘{review_diagnostic['eligible_count']}场参与有界候选调整；"
                "主胜/平局共享迁移上限0.5个百分点、大小球权重上限2个百分点；"
                "比分节奏混合按样本收缩；尚未证明准确率提升。"
                + review_diagnostic["strategy"])
    from domain.favorite_anomaly import lightweight_observation
    result["favorite_data_anomaly"] = lightweight_observation(base_dir, result)
    apply_selection_policy(result)
    result["score_protection"] = (score_protection(score_projection, result["selection_policy"])
                                  if score_status == "complete" else {})
    result["important_upset_alert"] = build_important_upset_alert(result)
    from domain.publication import complete_risk_review
    complete_risk_review(result, base_dir=base_dir or None, defer_publication=defer_publication)
    return result


def capture_okooo_snapshot(
    *,
    base_dir: str,
    league_name: str,
    home_team: str,
    away_team: str,
    match_date: str,
    match_time: str = "",
    match_id: str = "",
    okooo_driver: str = "local-chrome",
    okooo_headed: bool = False,
) -> Dict[str, Any]:
    resolved_match_id = str(match_id or "").strip()
    if not resolved_match_id:
        from okooo_save_snapshot import (
            _candidate_date_hints,
            _find_match_id_from_schedule_cache,
            _find_match_id_via_online_search,
            _load_alias_table,
        )

        alias_table = _load_alias_table()
        cached = _find_match_id_from_schedule_cache(
            league=league_name,
            team1=home_team,
            team2=away_team,
            candidate_dates=_candidate_date_hints(match_date, match_time),
            alias_table=alias_table,
        )
        resolved_match_id = str(cached.get("match_id") or "").strip()
        if not resolved_match_id:
            # 赛程缓存未命中（多因联赛页月份导航乱跳/卡死无法填充缓存）时，直接按
            # 队名在线搜索 MatchID，绕开脆弱的"热门页点联赛名→翻月份"导航链。
            online = _find_match_id_via_online_search(
                league=league_name,
                team1=home_team,
                team2=away_team,
                alias_table=alias_table,
            )
            resolved_match_id = str(online.get("match_id") or "").strip()
        if not resolved_match_id:
            raise RuntimeError(
                f"未能定位 MatchID: {league_name} {home_team} vs {away_team}；"
                "赛程缓存与在线搜索均未命中，请显式传入 --match-id"
            )

    script_path = Path(base_dir) / "okooo_save_snapshot.py"
    out_dir = Path(base_dir) / ".okooo-scraper" / "snapshots" / "runtime_only"
    out_dir.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        str(script_path),
        "--driver",
        okooo_driver,
        "--league",
        league_name,
        "--team1",
        home_team,
        "--team2",
        away_team,
        "--date",
        match_date,
        "--out-dir",
        str(out_dir),
        "--overwrite",
    ]
    if okooo_headed:
        command.append("--headed")
    if match_time:
        command.extend(["--time", match_time])
    command.extend(["--match-id", resolved_match_id])
    command.append("--strict-identity")

    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, check=True, cwd=base_dir, timeout=900)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(json.dumps({
            "status": "fetch_failed", "match_id": resolved_match_id,
            "league": league_name, "returncode": exc.returncode,
            "stderr": str(exc.stderr or "")[-6000:],
            "stdout": str(exc.stdout or "")[-2000:],
        }, ensure_ascii=False)) from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(json.dumps({
            "status": "fetch_timeout", "match_id": resolved_match_id,
            "league": league_name, "timeout_seconds": 900,
        }, ensure_ascii=False)) from exc
    output_lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    snapshot_path = None
    for line in reversed(output_lines):
        candidate = Path(line)
        if candidate.exists():
            snapshot_path = candidate
            break
    if snapshot_path is None:
        raise RuntimeError(f"未找到快照落盘路径: {completed.stdout.strip() or completed.stderr.strip()}")
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))

    from domain.live import LiveRefreshService
    from collectors.aliasing import load_team_alias_map, normalize_team_name
    from okooo_save_snapshot import _league_slug
    league_slug = _league_slug(league_name)
    verified_names = LiveRefreshService(base_dir, {}, None).verified_sfc_teams(
        snapshot, home_team=home_team, away_team=away_team,
        match_id=resolved_match_id, match_date=match_date, match_time=match_time,
        league_code=league_slug, league_name=league_name)
    aliases = load_team_alias_map(base_dir)
    headers_match = all(
        snapshot.get(side) and normalize_team_name(league_slug, snapshot[side], aliases)
        == normalize_team_name(league_slug, requested, aliases)
        for side, requested in (("home_team", home_team), ("away_team", away_team)))
    if not verified_names or not headers_match:
        raise RuntimeError(
            "快照独立身份校验失败: "
            f"expect={home_team} vs {away_team}, actual={snapshot.get('home_team')} vs {snapshot.get('away_team')}"
        )
    return snapshot


@verified_prediction
def predict_lightweight_match(
    *,
    base_dir: str,
    league_name: str,
    league_code: str,
    home_team: str,
    away_team: str,
    match_date: str,
    match_time: str = "",
    match_id: str = "",
    okooo_driver: str = "local-chrome",
    okooo_headed: bool = False,
) -> Dict[str, Any]:
    snapshot = capture_okooo_snapshot(
        base_dir=base_dir,
        league_name=league_name,
        home_team=home_team,
        away_team=away_team,
        match_date=match_date,
        match_time=match_time,
        match_id=match_id,
        okooo_driver=okooo_driver,
        okooo_headed=okooo_headed,
    )
    require_current_code("lightweight:before_inference")
    return build_lightweight_prediction_result(
        snapshot=snapshot,
        league_name=league_name,
        league_code=league_code,
        home_team=home_team,
        away_team=away_team,
        match_date=match_date,
        match_time=match_time,
        match_id=str(match_id or snapshot.get("match_id") or "").strip(),
        base_dir=base_dir,
    )
