from __future__ import annotations

import html as html_module
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from urllib.error import URLError
from runtime.code_version import require_current_code
from urllib.error import URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from domain.betting_decision import apply_betting_decision
from domain.football_pool import build_pool_portfolios
from domain.lightweight_prediction import predict_lightweight_match
from domain.market_quality import assess_full_real_market, enforce_full_real_market_gate
from domain.predictor import DomainPredictor
from domain.selection_policy import apply_selection_policy
from domain.upset_alert import build_important_upset_alert

# 与预测主链一致的 Agent 角色集，供 14 场收口处统一兜底精算师 persona。
_FOURTEEN_AGENT_ROLES = ["data_collector", "match_analyzer", "odds_analyzer"]


def _parse_sfc_1x2_odds(raw_text: Any) -> Dict[str, Any]:
    text = str(raw_text or "").strip()
    match = re.search(
        r"胜\s*([0-9]+(?:\.[0-9]+)?)\s*平\s*([0-9]+(?:\.[0-9]+)?)\s*负\s*([0-9]+(?:\.[0-9]+)?)",
        text,
    )
    if not match:
        return {}
    try:
        home, draw, away = (float(match.group(i)) for i in (1, 2, 3))
    except (TypeError, ValueError):
        return {}
    if min(home, draw, away) <= 1.0:
        return {}
    odds = {"home": home, "draw": draw, "away": away}
    return {
        "欧赔": {
            "initial": dict(odds),
            "final": dict(odds),
            "source": "sfc_issue_1x2",
        },
        "胜平负赔率": {
            "initial": dict(odds),
            "final": dict(odds),
            "source": "sfc_issue_1x2",
        },
        "source": "sfc_issue_1x2",
        "market_source": "sfc_issue_1x2",
    }


def _fourteen_real_market_gaps(result: Dict[str, Any]) -> List[str]:
    """14 场复用正式预测统一盘口质量门。"""
    snapshot = result.get("market_snapshot") if isinstance(result.get("market_snapshot"), dict) else {}
    return list(assess_full_real_market(snapshot)["missing_markets"])


def _enforce_fourteen_real_market_gate(result: Dict[str, Any]) -> Dict[str, Any]:
    return enforce_full_real_market_gate(result, gate_key="fourteen_market_gate")


def _ensure_actuary_persona(result: Dict[str, Any]) -> Dict[str, Any]:
    """14 场收口兜底：保证每条预测结果都带精算师 persona（含异常/边界场）。

    这是「所有比赛都必须加精算师角色」的收口处——不论 formal/lightweight 子路径产出如何、
    或异常分支构造的最小结果，统一经此补齐 runtime_profile，覆盖当前及未来所有子分支。
    复用 agent_runtime_registry.ensure_runtime_profile 单一实现，已带 persona 的结果零回归保留。
    """
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if project_root not in sys.path:
        sys.path.insert(0, project_root)
    try:
        from agent_runtime_registry import ensure_runtime_profile

        return ensure_runtime_profile(result, _FOURTEEN_AGENT_ROLES)
    except Exception:
        # registry 不可导入时的最后兜底：直接写入结构合法的最小 persona。
        if isinstance(result, dict) and not isinstance(result.get("runtime_profile"), dict):
            result["runtime_profile"] = {
                "persona": {"persona_key": "football_actuary", "dimension_schema_version": "standard-six-v1"},
                "agent_roles": list(_FOURTEEN_AGENT_ROLES),
                "dimension_schema_version": "standard-six-v1",
            }
        return result


SPORTTERY_NOTICE_INDEX_URL = "https://www.sporttery.cn/ctzc/zcgg/"
DEFAULT_OUTPUT_RELATIVE_PATH = Path("fourteen_matches") / "14场赛事预测.md"

# 澳客14场胜负彩专页联赛名 -> 正式引擎 league_code（有目录化球队强度）。
FORMAL_LEAGUE_CODES = {
    "英超": "premier_league",
    "西甲": "la_liga",
    "意甲": "serie_a",
    "德甲": "bundesliga",
    "法甲": "ligue_1",
    "欧冠": "champions_league",
    "欧联": "europa_league",
    "欧罗巴": "europa_league",
    "欧协联": "conference_league",
    "世界杯": "world_cup",
}

# 无目录化强度、走轻量模式（盘口 + 阵容首发身价/伤停数据面）的联赛名 -> runtime code。
LIGHTWEIGHT_LEAGUE_CODES = {
    "瑞超": "allsvenskan",
    "挪超": "eliteserien",
    "芬超": "veikkausliiga",
    "英冠": "championship",
    "德乙": "bundesliga_2",
    "法乙": "ligue_2",
    "葡超": "primeira_liga",
    "土超": "super_lig",
    "意大利杯": "coppa_italia",
    "意大利": "coppa_italia",
    "德国杯": "dfb_pokal",
    "法国杯": "coupe_de_france",
    "英格兰联赛杯": "efl_cup",
    "沙特联": "saudi_pro_league",
}


def _fetch_text(url: str) -> str:
    request = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    with urlopen(request, timeout=30) as response:
        raw = response.read()
    return raw.decode("utf-8", "ignore")


def _clean_html_text(fragment: str) -> str:
    text = re.sub(r"<br\s*/?>", " ", fragment, flags=re.I)
    text = re.sub(r"</p\s*>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html_module.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _latest_notice_url() -> str:
    html = _fetch_text(SPORTTERY_NOTICE_INDEX_URL)
    links = re.findall(r'<a href="([^"]+\.html)">([^<]+)</a>', html)
    for href, title in links:
        if "奖期竞猜场次安排" in title:
            return urljoin(SPORTTERY_NOTICE_INDEX_URL, href)
    raise RuntimeError("未找到最新足彩奖期竞猜场次安排公告")


def parse_issue_notice(issue: str, notice_url: str = "") -> Dict[str, Any]:
    normalized_issue = str(issue or "").strip().replace("第", "").replace("期", "")
    if not normalized_issue:
        raise ValueError("issue 不能为空")
    resolved_notice_url = str(notice_url or "").strip() or _latest_notice_url()
    html = _fetch_text(resolved_notice_url)
    rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, flags=re.S | re.I)

    current_issue = ""
    current_league_name = ""
    matches: List[Dict[str, Any]] = []
    for row in rows:
        cells = [_clean_html_text(cell) for cell in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", row, flags=re.S | re.I)]
        cells = [cell for cell in cells if cell]
        if not cells:
            continue

        head = cells[0]
        if re.fullmatch(r"第?\d{5}期?", head):
            current_issue = head.replace("第", "").replace("期", "")
            current_league_name = ""
            cells = cells[1:]
        if current_issue != normalized_issue:
            continue
        if len(cells) >= 5:
            league_name, slot, home_team, away_team, match_date = cells[:5]
            current_league_name = league_name
        elif len(cells) == 4 and current_league_name:
            league_name = current_league_name
            slot, home_team, away_team, match_date = cells[:4]
        else:
            continue
        if not slot.isdigit():
            continue
        matches.append(
            {
                "issue": normalized_issue,
                "slot": int(slot),
                "league_name": league_name,
                "home_team": home_team,
                "away_team": away_team,
                "match_date": match_date,
            }
        )

    matches.sort(key=lambda item: item["slot"])
    if not matches:
        raise RuntimeError(f"未能在公告中解析到第{normalized_issue}期 14 场赛程")
    return {
        "issue": normalized_issue,
        "notice_url": resolved_notice_url,
        "match_count": len(matches),
        "matches": matches,
    }


def _issue_output_path(base_dir: str, explicit_output: str = "") -> Path:
    if explicit_output:
        return Path(explicit_output).expanduser().resolve()
    return (Path(base_dir).resolve() / DEFAULT_OUTPUT_RELATIVE_PATH).resolve()


def _load_sfc_issue_cache(base_dir: str, issue: str) -> Dict[str, Any]:
    normalized_issue = str(issue or "").strip().replace("第", "").replace("期", "")
    if not normalized_issue:
        return {}
    cache_path = Path(base_dir).resolve() / ".okooo-scraper" / "sfc" / f"{normalized_issue}.json"
    try:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    matches = cached.get("matches") if isinstance(cached.get("matches"), list) else []
    if str(cached.get("issue") or "").strip() != normalized_issue or len(matches) != 14:
        return {}
    cached = dict(cached)
    cached["cache_path"] = str(cache_path)
    cached["fixture_cache_reused"] = True
    return cached


def _resolve_mode(league_name: str) -> Dict[str, str]:
    if league_name in FORMAL_LEAGUE_CODES:
        return {
            "mode": "formal",
            "league_code": FORMAL_LEAGUE_CODES[league_name],
            "league_name": league_name,
        }
    return {
        "mode": "lightweight",
        "league_code": LIGHTWEIGHT_LEAGUE_CODES.get(league_name, "runtime_only"),
        "league_name": league_name,
    }


def _ensure_schedule_cache(base_dir: str, league_name: str, match_date: str) -> None:
    script_path = Path(base_dir).resolve() / "okooo_fetch_daily_schedule.py"
    command = [
        sys.executable,
        str(script_path),
        "--league",
        league_name,
        "--date",
        match_date,
    ]
    subprocess.run(
        command,
        cwd=base_dir,
        check=False,
        capture_output=True,
        text=True,
        timeout=240,
    )


def _probability_summary(result: Dict[str, Any]) -> str:
    final_probabilities = result.get("final_probabilities") if isinstance(result.get("final_probabilities"), dict) else {}
    all_probabilities = result.get("all_probabilities") if isinstance(result.get("all_probabilities"), dict) else {}
    if final_probabilities:
        return (
            f"主{float(final_probabilities.get('home_win') or 0.0):.1%} / "
            f"平{float(final_probabilities.get('draw') or 0.0):.1%} / "
            f"客{float(final_probabilities.get('away_win') or 0.0):.1%}"
        )
    if all_probabilities:
        return (
            f"主{float(all_probabilities.get('主胜') or 0.0):.1%} / "
            f"平{float(all_probabilities.get('平局') or 0.0):.1%} / "
            f"客{float(all_probabilities.get('客胜') or 0.0):.1%}"
        )
    return "-"


def _score_summary(result: Dict[str, Any]) -> str:
    score_bucket = result.get("score_bucket") if isinstance(result.get("score_bucket"), dict) else {}
    if score_bucket.get("available"):
        label = str(score_bucket.get("label") or score_bucket.get("prediction") or "").strip()
        probability = float(score_bucket.get("probability") or 0.0)
        if label:
            return f"比分桶 {label} ({probability:.1%})"
    top_scores = result.get("top_scores") if isinstance(result.get("top_scores"), list) else []
    scores: List[str] = []
    for item in top_scores[:3]:
        if isinstance(item, (list, tuple)) and item:
            scores.append(str(item[0]))
        else:
            text = str(item or "").strip()
            if text:
                scores.append(text)
    from feishu_prediction_layout import compact_score_protection, compact_score_text
    protection = compact_score_protection(result)
    summary = " > ".join(scores) if scores else "-"
    from domain.lightweight_score_projection import SCORE_SCHEMAS
    if result.get("score_probability_semantics") in SCORE_SCHEMAS:
        summary = compact_score_text(result)
    return summary + ("；" + protection if protection else "")


def _ou_summary(result: Dict[str, Any]) -> str:
    from domain.totals_settlement import totals_pick
    over_under = result.get("over_under") if isinstance(result.get("over_under"), dict) else {}
    if over_under.get("available") and totals_pick(over_under) is None:
        line = over_under.get("line")
        line_label = f"{float(line):g}" if isinstance(line, (int, float)) else "?"
        tag = "不下注" if over_under.get("neutral_reason") == "ou_neutral_policy" else (
            "动机扭曲" if over_under.get("stakes_neutral") else "证据不足")
        return f"中性 {line_label} ({tag})"
    if over_under.get("available"):
        line = over_under.get("line")
        line_label = f"{float(line):g}" if isinstance(line, (int, float)) else "?"
        over = float(over_under.get("over") or 0.0)
        under = float(over_under.get("under") or 0.0)
        direction = "大球" if totals_pick(over_under)["side"] == "大" else "小球"
        confidence = over if direction == "大球" else under
        if over_under.get("probability_semantics") == "price_implied_weight":
            return f"{direction} {line_label} (盘口权重 {confidence:.1%}，非赢盘概率)"
        if over_under.get("probability_semantics") == "review_adjusted_stake_weight":
            return f"{direction} {line_label} (复盘候选权重 {confidence:.1%}，非赢盘概率)"
        return f"{direction} {line_label} ({confidence:.1%})"
    reason = str(over_under.get("reason") or "").strip()
    return f"待补真实盘口({reason})" if reason else "-"


def _note_summary(result: Dict[str, Any]) -> str:
    if result.get("prediction_blocked"):
        reason = str(result.get("blocked_reason") or "missing_real_market_line").strip()
        return f"预测阻断: {reason}"
    review = result.get("review_learning") or {}
    review_note = ""
    if review.get("applied"):
        draw = float(review.get("actual_draw_shift") or 0) * 100
        over = float(review.get("actual_over_weight_shift") or 0) * 100
        home = float(review.get("actual_home_shift") or 0) * 100
        pace = float((review.get("calibration") or {}).get("pace_mixture") or 0)
        protection = ("补防平；" if draw > 0 else "") + (
            "加强小比分保护" if over < 0 else "加强大比分保护" if over > 0 else "")
        review_note = (f"前日复盘候选：主胜{home:+.2f}点/平局{draw:+.2f}点/"
                       f"大球权重{over:+.2f}点；比分节奏混合{pace:.2%}；"
                       f"{protection}；待验证。 ")
    alert = result.get("important_upset_alert") if isinstance(result.get("important_upset_alert"), dict) else build_important_upset_alert(result)
    if alert.get("available"):
        display = alert.get("display") if isinstance(alert.get("display"), dict) else {}
        note = str(display.get("note") or "").strip()
        if note:
            return review_note + note
    risk = result.get("upset_potential") if isinstance(result.get("upset_potential"), dict) else {}
    factors = [str(item).strip() for item in (risk.get("factors") or []) if str(item).strip()]
    euro_similarity = result.get("euro_upset_similarity")
    if not isinstance(euro_similarity, dict):
        euro_similarity = risk.get("euro_upset_similarity") if isinstance(risk.get("euro_upset_similarity"), dict) else {}
    euro_hint = str(euro_similarity.get("hint") or "").strip() if euro_similarity.get("available") else ""
    notes = []
    if euro_hint:
        notes.append(f"欧赔相似盘: {euro_hint}")
    notes.extend(factors[:2])
    if notes:
        return review_note + " / ".join(notes[:3]).replace("|", "/")
    explanation = str(result.get("retrieved_memory_explanation") or "").strip()
    return review_note + explanation.replace("|", "/") if explanation else review_note or "-"


def _prediction_label(result: Dict[str, Any]) -> str:
    return str(result.get("prediction") or "数据不完整").strip() or "数据不完整"


def _confidence_value(result: Dict[str, Any]) -> float:
    try:
        return float(result.get("confidence") or 0.0)
    except Exception:
        return 0.0


def _final_probabilities(result: Dict[str, Any]) -> Dict[str, float]:
    raw = result.get("final_probabilities") if isinstance(result.get("final_probabilities"), dict) else {}
    if raw:
        return {
            "主胜": float(raw.get("home_win") or 0.0),
            "平局": float(raw.get("draw") or 0.0),
            "客胜": float(raw.get("away_win") or 0.0),
        }
    all_probs = result.get("all_probabilities") if isinstance(result.get("all_probabilities"), dict) else {}
    return {
        "主胜": float(all_probs.get("主胜") or 0.0),
        "平局": float(all_probs.get("平局") or 0.0),
        "客胜": float(all_probs.get("客胜") or 0.0),
    }


def _ou_detail(result: Dict[str, Any]) -> Dict[str, Any]:
    from domain.totals_settlement import totals_pick
    over_under = result.get("over_under") if isinstance(result.get("over_under"), dict) else {}
    if not over_under.get("available"):
        return {"available": False, "direction": "缺失", "line": None, "confidence": 0.0}
    if totals_pick(over_under) is None:
        return {
            "available": True,
            "neutral": True,
            "direction": "中性",
            "line": over_under.get("line"),
            "confidence": 0.0,
        }
    over = float(over_under.get("over") or 0.0)
    under = float(over_under.get("under") or 0.0)
    return {
        "available": True,
        "neutral": False,
        "direction": "大球" if totals_pick(over_under)["side"] == "大" else "小球",
        "line": over_under.get("line"),
        "confidence": over if totals_pick(over_under)["side"] == "大" else under,
        "probability_semantics": over_under.get("probability_semantics"),
    }


def _confidence_bucket(value: float) -> str:
    if value >= 0.6:
        return "高置信(>=60%)"
    if value >= 0.45:
        return "中高置信(45%-60%)"
    if value >= 0.38:
        return "均衡偏向(38%-45%)"
    return "低置信(<38%)"


def _safe_pct(value: float) -> str:
    return f"{value:.1%}"


def _ordered_probability_labels(probs: Dict[str, float]) -> List[str]:
    return [label for label, _ in sorted(probs.items(), key=lambda item: item[1], reverse=True)]


def _basic_surface_label(prediction: str, confidence: float, gap: float) -> str:
    if gap < 0.08:
        return "基础面均衡，首选优势很薄"
    if confidence >= 0.60 and gap >= 0.30:
        return f"{prediction}基础面压制明显"
    if confidence >= 0.50:
        return f"{prediction}基础面占优但非绝对"
    return f"{prediction}轻微占优，容错偏低"


def _upset_reassessment(row: Dict[str, Any]) -> Dict[str, Any]:
    policy = row.get("selection_policy") if isinstance(row.get("selection_policy"), dict) else {}
    if policy.get("available"):
        score = int(policy.get("risk_index") or 0)
        return {
            "level": "高" if score >= 70 else "中高" if score >= 45 else "中" if (
                score >= 34 or policy.get("forbid_single")) else "低",
            "score": score,
            "basic": _basic_surface_label(
                str(row.get("prediction") or ""),
                float(row.get("confidence") or 0.0),
                float(row.get("gap") or 0.0),
            ),
            "triggers": "、".join(policy.get("reasons") or []) or "暂无明显冷门触发",
            "cover": str(policy.get("advice") or ""),
        }
    prediction = str(row.get("prediction") or "")
    confidence = float(row.get("confidence") or 0.0)
    gap = float(row.get("gap") or 0.0)
    note = str(row.get("note") or "")
    league = str(row.get("league") or "")
    ou = row.get("ou") if isinstance(row.get("ou"), dict) else {}
    probs = row.get("probs") if isinstance(row.get("probs"), dict) else {}
    ranked_labels = _ordered_probability_labels(probs)
    second_choice = ranked_labels[1] if len(ranked_labels) > 1 else "平局"
    third_choice = ranked_labels[2] if len(ranked_labels) > 2 else "客胜"
    high_variance_leagues = {"瑞超", "挪超", "芬超", "英冠", "葡超", "土超"}

    score = 18
    triggers: List[str] = []
    if league in high_variance_leagues:
        score += 8
        triggers.append("次级/北欧联赛波动")
    if gap < 0.06:
        score += 30
        triggers.append("概率差极小")
    elif gap < 0.10:
        score += 22
        triggers.append("概率差偏小")
    elif gap < 0.15:
        score += 14
        triggers.append("首选优势不厚")
    if confidence < 0.45:
        score += 18
        triggers.append("首选置信不足45%")
    elif confidence < 0.55:
        score += 10
        triggers.append("中低置信")
    if "欧赔走弱主队" in note or "盘口退盘" in note:
        score += 18
        triggers.append("热门方向赔率/盘口逆向")
    if "防热度集中" in note:
        score += 8
        triggers.append("热门热度集中")
    if "升盘配高水" in note:
        score += 10
        triggers.append("让步阻力")
    if bool(ou.get("available")):
        try:
            line = float(ou.get("line") or 0.0)
        except Exception:
            line = 0.0
        if line >= 3.0:
            score += 5
            triggers.append("高进球线增加赛果离散")
    if confidence >= 0.60 and gap >= 0.35 and "热门方向赔率/盘口逆向" not in triggers:
        score -= 12
        triggers.append("基础面压制抵消部分冷意")

    if score >= 58:
        level = "高"
    elif score >= 46:
        level = "中高"
    elif score >= 34:
        level = "中"
    else:
        level = "低"

    if prediction == "主胜":
        if gap < 0.08:
            cover = f"首选3，重点防{second_choice}，大复式带{third_choice}"
        elif "欧赔走弱主队" in note or "盘口退盘" in note:
            cover = "首选3，降胆，优先防平(3/1)"
        else:
            cover = "主胜可保留，冷门只做小防平"
    elif prediction == "客胜":
        if gap < 0.08:
            cover = f"首选0，重点防{second_choice}，大复式带{third_choice}"
        else:
            cover = "客胜方向可留，优先防平(0/1)"
    elif prediction == "平局":
        cover = "平局作冷门核心，胜负两端按赔率补防"
    else:
        cover = "数据不足，建议全包或跳过"

    return {
        "level": level,
        "score": max(0, min(100, score)),
        "basic": _basic_surface_label(prediction, confidence, gap),
        "triggers": "、".join(triggers[:4]) if triggers else "暂无明显冷门触发",
        "cover": cover,
    }


def _selection_advice(result: Dict[str, Any]) -> str:
    policy = result.get("selection_policy") if isinstance(result.get("selection_policy"), dict) else {}
    if policy.get("available") or policy.get("action") == "blocked":
        advice = str(policy.get("advice") or "").strip()
        if advice:
            return advice
    alert = result.get("important_upset_alert") if isinstance(result.get("important_upset_alert"), dict) else build_important_upset_alert(result)
    if alert.get("available"):
        display = alert.get("display") if isinstance(alert.get("display"), dict) else {}
        advice = str(display.get("advice") or "").strip()
        if advice:
            return advice
    label = _prediction_label(result)
    confidence = _confidence_value(result)
    probs = _final_probabilities(result)
    ranked = sorted(probs.values(), reverse=True)
    gap = ranked[0] - ranked[1] if len(ranked) >= 2 else 0.0
    note = _note_summary(result)
    has_home_drift = "欧赔走弱主队" in note or "盘口退盘" in note
    has_hot_risk = "防热度集中" in note

    if gap < 0.08:
        return f"{label}仅小幅领先，建议复选/防冷"
    if label == "主胜":
        if confidence >= 0.60 and has_home_drift:
            return "主胜仍为首选，但降胆级别，复式优先防平(3/1)"
        if confidence >= 0.60:
            return "主胜可作首选胆，热度高时防平"
        if has_home_drift:
            return "主胜倾向但盘口有逆向信号，建议防平"
        if has_hot_risk:
            return "主胜首选，防热门过热"
        return "主胜首选，谨慎单选"
    if label == "客胜":
        if confidence >= 0.55:
            return "客胜首选，防平优先"
        return "客胜倾向，建议复选防平"
    if label == "平局":
        return "平局为首选信号，建议搭配胜负复选"
    return "数据不足，不建议单选"


def _render_detailed_analysis(report: Dict[str, Any]) -> str:
    predictions = [
        item for item in report.get("predictions", [])
        if isinstance(item, dict)
        and not item.get("error")
        and not ((item.get("result") if isinstance(item.get("result"), dict) else {}).get("prediction_blocked"))
    ]
    if not predictions:
        return "### 数据分析\n\n- 暂无可分析的成功预测场次。\n"

    prediction_counts: Counter[str] = Counter()
    mode_counts: Counter[str] = Counter()
    league_counts: Counter[str] = Counter()
    confidence_buckets: Counter[str] = Counter()
    ou_counts: Counter[str] = Counter()
    risk_counts: Counter[str] = Counter()
    league_stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"count": 0, "confidence_sum": 0.0, "predictions": Counter()})
    rows_for_ranking: List[Dict[str, Any]] = []
    missing_ou = 0
    total_confidence = 0.0

    for item in predictions:
        result = item.get("result") if isinstance(item.get("result"), dict) else {}
        label = _prediction_label(result)
        confidence = _confidence_value(result)
        total_confidence += confidence
        league = str(item.get("league_name") or "-")
        mode = str(item.get("mode") or "-")
        ou = _ou_detail(result)
        note = _note_summary(result)

        prediction_counts[label] += 1
        mode_counts[mode] += 1
        league_counts[league] += 1
        confidence_buckets[_confidence_bucket(confidence)] += 1
        if ou["available"]:
            ou_counts[str(ou["direction"])] += 1
        else:
            missing_ou += 1
        for factor in [part.strip() for part in note.split("/") if part.strip() and part.strip() != "-"]:
            risk_counts[factor] += 1

        league_stats[league]["count"] += 1
        league_stats[league]["confidence_sum"] += confidence
        league_stats[league]["predictions"][label] += 1
        probs = _final_probabilities(result)
        ranked_probs = sorted(probs.values(), reverse=True)
        gap = ranked_probs[0] - ranked_probs[1] if len(ranked_probs) >= 2 else 0.0
        rows_for_ranking.append(
            {
                "slot": item.get("slot"),
                "league": league,
                "match": f"{item.get('home_team')} vs {item.get('away_team')}",
                "prediction": label,
                "confidence": confidence,
                "gap": gap,
                "probs": probs,
                "ou": ou,
                "note": note,
                "advice": _selection_advice(result),
                "selection_policy": result.get("selection_policy") if isinstance(result.get("selection_policy"), dict) else {},
            }
        )

    total = len(predictions)
    avg_confidence = total_confidence / total if total else 0.0
    high_confidence = sorted(rows_for_ranking, key=lambda row: row["confidence"], reverse=True)[:5]
    balanced = sorted(rows_for_ranking, key=lambda row: row["gap"])[:5]
    ou_total = sum(ou_counts.values())

    lines = [
        "### 数据分析",
        "",
        "#### 总体倾向",
        "",
        f"- 本期成功纳入分析 `{total}` 场，平均置信度 `{_safe_pct(avg_confidence)}`。",
        "- 胜平负倾向: "
        + " / ".join(f"{key}{value}场({_safe_pct(value / total)})" for key, value in prediction_counts.most_common()),
        "- 预测模式: " + " / ".join(f"{key}{value}场" for key, value in mode_counts.most_common()),
        "- 置信度分层: "
        + " / ".join(f"{key}{value}场" for key, value in confidence_buckets.most_common()),
        "",
        "#### 联赛分布",
        "",
        "| 联赛 | 场次 | 主胜 | 平局 | 客胜 | 平均置信度 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for league, stat in sorted(league_stats.items(), key=lambda kv: (-int(kv[1]["count"]), kv[0])):
        count = int(stat["count"])
        pred_counter = stat["predictions"]
        avg = float(stat["confidence_sum"]) / count if count else 0.0
        lines.append(
            f"| {league} | {count} | {pred_counter.get('主胜', 0)} | {pred_counter.get('平局', 0)} | {pred_counter.get('客胜', 0)} | {_safe_pct(avg)} |"
        )

    from feishu_prediction_layout import paired_odds_lines
    paired_sections = []
    for item in predictions:
        comparison = paired_odds_lines(item.get("result") or {})
        if comparison:
            paired_sections.append(
                f"第{item.get('slot')}场 {item.get('home_team')}—{item.get('away_team')}：\n\n"
                + "\n".join("- " + line for line in comparison))
    if paired_sections:
        lines.extend(["", "#### 对子赔率自动对比", "", "\n\n".join(paired_sections)])
    from domain.favorite_anomaly import display_lines
    anomaly_sections = []
    for item in predictions:
        diagnostics = display_lines(item.get("result") or {})
        if diagnostics:
            anomaly_sections.append(f"第{item.get('slot')}场 {item.get('home_team')}—"
                                    f"{item.get('away_team')}：\n\n"
                                    + "\n".join("- " + line for line in diagnostics))
    if anomaly_sections:
        lines.extend(["", "#### 热门赢球与赢盘数据检测", "", "\n\n".join(anomaly_sections)])

    lines.extend(
        [
            "",
            "#### 大小球与进球线",
            "",
            "- 大小球倾向: "
            + (" / ".join(f"{key}{value}场({_safe_pct(value / ou_total)})" for key, value in ou_counts.most_common()) if ou_total else "暂无真实大小球线"),
            f"- 缺失真实大小球盘口: `{missing_ou}` 场。",
            "",
            "| 场次 | 对阵 | 方向 | 盘口 | 强度 |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for row in rows_for_ranking:
        ou = row["ou"]
        if not ou["available"]:
            continue
        line = ou.get("line")
        line_label = f"{float(line):g}" if isinstance(line, (int, float)) else "-"
        strength = _safe_pct(float(ou.get("confidence") or 0.0))
        if ou.get("probability_semantics") == "price_implied_weight":
            strength = f"盘口权重 {strength}，非赢盘概率"
        lines.append(f"| {row['slot']} | {row['match']} | {ou['direction']} | {line_label} | {strength} |")

    lines.extend(
        [
            "",
            "#### 高置信方向",
            "",
            "| 场次 | 联赛 | 对阵 | 预测 | 置信度 | 概率差 | 主要风险提示 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in high_confidence:
        lines.append(
            f"| {row['slot']} | {row['league']} | {row['match']} | {row['prediction']} | {_safe_pct(row['confidence'])} | {_safe_pct(row['gap'])} | {str(row['note']).replace('|', '/')}；{row['advice']} |"
        )

    lines.extend(
        [
            "",
            "#### 均衡与防冷场次",
            "",
            "| 场次 | 联赛 | 对阵 | 首选 | 概率差 | 处理建议 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in balanced:
        advice = str(row.get("advice") or "首选可用，但不宜做强胆")
        lines.append(
            f"| {row['slot']} | {row['league']} | {row['match']} | {row['prediction']} | {_safe_pct(row['gap'])} | {advice} |"
        )

    upset_rows = sorted(
        [{**row, "upset": _upset_reassessment(row)} for row in rows_for_ranking],
        key=lambda row: (-int(row["upset"]["score"]), int(row["slot"] or 0)),
    )
    lines.extend(
        [
            "",
            "#### 爆冷重评",
            "",
            "- 口径: 次级/北欧联赛默认提高波动权重，再叠加基础面强弱、概率差、赔率/盘口逆向、热度集中和大小球离散度。",
            "- 爆冷定义: 相对当前首选赛果的反向或平局风险，不等于直接推翻首选。",
            "",
            "| 场次 | 联赛 | 对阵 | 首选 | 爆冷等级 | 冷门指数 | 基础数据面 | 触发因素 | 复选建议 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in upset_rows:
        upset = row["upset"]
        lines.append(
            f"| {row['slot']} | {row['league']} | {row['match']} | {row['prediction']} | {upset['level']} | {upset['score']} | {upset['basic']} | {upset['triggers']} | {upset['cover']} |"
        )

    if risk_counts:
        lines.extend(["", "#### 风险信号 Top", ""])
        for factor, count in risk_counts.most_common(8):
            lines.append(f"- `{factor}`: {count} 场")

    lines.append("")
    return "\n".join(lines)


def _render_pool_portfolios(report: Dict[str, Any]) -> str:
    portfolios = report.get("pool_portfolios") if isinstance(report.get("pool_portfolios"), dict) else {}
    renjiu = portfolios.get("renjiu") if isinstance(portfolios.get("renjiu"), dict) else {}
    fourteen = portfolios.get("fourteen") if isinstance(portfolios.get("fourteen"), dict) else {}
    lines = ["### 组合风控方案", ""]
    trial = portfolios.get("trial_renjiu") or {}
    if trial and not trial.get("plans") and trial.get("reason"):
        lines.append(f"- 任9候选档未生成：{trial['reason']}。")
    for plan in trial.get("plans", []):
        if not plan.get("available"):
            lines.append(f"- 任9候选{plan['budget']}元档不可生成：{plan['reason']}。")
            continue
        lines.extend([
            f"- 任9候选{plan['budget']}元档：{plan['lines']}注/{plan['cost']}元，"
            f"联合组合覆盖率{plan['joint_combination_coverage']:.2%}。",
            f"- {plan['coverage_note']}",
            "- 指定联合情景：" + "；".join(
                f"{s['assignments']}覆盖{s['covered_lines']}注（最低{s['minimum']}）"
                for s in plan["scenario_coverage"] if s["kind"] == "joint"),
            "", "```text", *plan["tickets"], "```", ""])
    if renjiu.get("available"):
        lines.extend(
            [
                f"- 任九预算方案: `{renjiu.get('ticket_lines')}注 / {renjiu.get('cost'):.0f}元`，"
                f"剩余预算 `{renjiu.get('unused_budget'):.0f}元`。",
                "- 约束: 同联赛最多4场、同一首选方向最多6场、高风险最多3场、盘口回避最多1场。",
                "",
                "| 场次 | 联赛 | 对阵 | 选择 | 风险 |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for row in renjiu.get("picks") or []:
            lines.append(
                f"| {row['slot']} | {row['league']} | {row['match']} | {row['selection_text']} | {row['risk_index']} |"
            )
    else:
        lines.append(f"- 任九预算方案不可生成: {renjiu.get('reason') or '数据不足'}。")

    lines.append("")
    if fourteen.get("available"):
        lines.append(
            f"- 14场最小硬闸门方案: `{fourteen.get('ticket_lines')}注 / {fourteen.get('cost'):.0f}元`。"
        )
    else:
        lines.append(
            f"- 14场预算方案不可执行: {fourteen.get('reason') or '数据不足'}"
            + (
                f"，硬闸门最低成本 `{fourteen.get('cost'):.0f}元`。"
                if isinstance(fourteen.get("cost"), (int, float))
                else "。"
            )
        )
    lines.append("")
    return "\n".join(lines)


def _render_issue_section(report: Dict[str, Any]) -> str:
    issue = report["issue"]
    generated_at = report["generated_at"]
    notice_url = report["notice_url"]
    rows = [
        f'<a id="issue-{issue}"></a>',
        "",
        f"## 第{issue}期",
        "",
        f"- 生成时间: `{generated_at}`",
        f"- 公告来源: [sporttery]({notice_url})",
        f"- 预测场次: `{report['match_count']}`",
        f"- 成功: `{report['success_count']}`",
        f"- 失败: `{report['error_count']}`",
        f"- 阻断: `{report['blocked_count']}`",
        "",
        "| 场次 | 联赛 | 对阵 | 日期 | 模式 | 预测 | 概率 | 比分/比分桶 | 大小球 | 备注 | 处理建议 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in report["predictions"]:
        match_label = f"{item['home_team']} vs {item['away_team']}"
        if item.get("error"):
            rows.append(
                f"| {item['slot']} | {item['league_name']} | {match_label} | {item['match_date']} | {item['mode']} | 失败 | - | - | - | {str(item['error']).replace('|', '/')} | 暂不选择 |"
            )
            continue
        result = item["result"]
        if result.get("prediction_blocked"):
            reason = str(result.get("blocked_reason") or "missing_real_market_line").replace("|", "/")
            gaps = (result.get("market_quality_gate") or {}).get("missing_markets")
            if gaps is None:
                gaps = result.get("missing_markets")
            if gaps is None:
                gaps = _fourteen_real_market_gaps(result)
            if gaps:
                ou = "待补真实盘口"
                advice = "暂停预测，重新抓全真实盘口"
            elif "identity" in reason or "fixture" in reason:
                ou = "未发布"
                advice = "核对MatchID、主客顺序、开球时间与比赛状态"
            elif "manifest" in reason or "consumption" in reason or "feature" in reason:
                ou = "未发布"
                advice = "完成模型与实际推理包资格核验"
            else:
                ou = "未发布"
                advice = "按阻断原因修复后复查"
            details = sorted(set(str(error) for name in (
                "manifest_gate", "inference_consumption_gate", "feature_snapshot")
                for error in ((result.get(name) or {}).get("errors") or [])))
            note = "预测阻断: " + reason
            if details:
                note += "; " + "; ".join(details).replace("|", "/")
            rows.append(
                f"| {item['slot']} | {item['league_name']} | {match_label} | {item['match_date']} | {item['mode']} | 阻断 | - | - | {ou} | {note} | {advice} |"
            )
            continue
        prediction = str(result.get("prediction") or "数据不完整")
        confidence = float(result.get("confidence") or 0.0)
        rows.append(
            "| {slot} | {league} | {match_label} | {match_date} | {mode} | {prediction} ({confidence:.1%}) | {probabilities} | {scores} | {ou} | {note} | {advice} |".format(
                slot=item["slot"],
                league=item["league_name"],
                match_label=match_label,
                match_date=item["match_date"],
                mode=item["mode"],
                prediction=prediction,
                confidence=confidence,
                probabilities=_probability_summary(result).replace("|", "/"),
                scores=_score_summary(result).replace("|", "/"),
                ou=_ou_summary(result).replace("|", "/"),
                note=_note_summary(result).replace("|", "/"),
                advice=_selection_advice(result).replace("|", "/"),
            )
        )
    rows.append("")
    rows.append(_render_detailed_analysis(report))
    rows.append(_render_pool_portfolios(report))
    return "\n".join(rows)


_ISSUE_BLOCK_PATTERN = re.compile(
    r"<!-- ctzc14:start:(?P<issue>\d+) -->.*?<!-- ctzc14:end:(?P=issue) -->",
    flags=re.S,
)


def _normalize_issue_block(issue: str, block: str) -> str:
    anchor = f'<a id="issue-{issue}"></a>'
    if anchor not in block:
        start_marker = f"<!-- ctzc14:start:{issue} -->"
        block = block.replace(start_marker, f"{start_marker}\n{anchor}\n", 1)
    back_link = "[返回期号索引](#issue-index)"
    if back_link not in block:
        end_marker = f"<!-- ctzc14:end:{issue} -->"
        block = block.replace(end_marker, f"{back_link}\n\n{end_marker}", 1)
    return block.strip()


def _issue_index_row(issue: str, block: str) -> str:
    def extract(pattern: str, default: str = "-") -> str:
        match = re.search(pattern, block)
        return match.group(1).strip() if match else default

    generated_at = extract(r"- 生成时间: `([^`]+)`")
    match_count = extract(r"- 预测场次: `(\d+)`", "0")
    success_count = extract(r"- 成功: `(\d+)`", "0")
    blocked_count = extract(r"- 阻断: `(\d+)`", "0")
    error_count = extract(r"- 失败: `(\d+)`", "0")
    dates = sorted(set(re.findall(r"\|\s*\d+\s*\|[^|\n]*\|[^|\n]*\|\s*(\d{4}-\d{2}-\d{2})\s*\|", block)))
    match_dates = "、".join(dates) if dates else "-"
    status = "完整" if blocked_count == "0" and error_count == "0" else "需复核"
    return (
        f"| [第{issue}期](#issue-{issue}) | {match_dates} | {generated_at} | "
        f"{match_count} | {success_count} | {blocked_count} | {error_count} | {status} |"
    )


def _organize_issue_markdown(content: str, issue: str, section: str) -> str:
    blocks = {
        match.group("issue"): _normalize_issue_block(match.group("issue"), match.group(0))
        for match in _ISSUE_BLOCK_PATTERN.finditer(content)
    }
    blocks[str(issue)] = _normalize_issue_block(str(issue), section)
    ordered_issues = sorted(blocks, key=lambda value: int(value), reverse=True)
    latest_issue = ordered_issues[0]
    lines = [
        "# 14场赛事预测",
        "",
        "> 该文件用于独立记录传统足彩 14 场期次预测，不写入五大联赛 `teams_*.md`。",
        "",
        '<a id="issue-index"></a>',
        "",
        "## 期号索引",
        "",
        f"- 已归档 `{len(ordered_issues)}` 期，最新一期：[第{latest_issue}期](#issue-{latest_issue})。",
        "- 点击期号可直接跳转；正文按期号从新到旧排列。",
        "",
        "| 期号 | 比赛日期 | 生成时间 | 场次 | 成功 | 阻断 | 失败 | 状态 |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    lines.extend(_issue_index_row(item, blocks[item]) for item in ordered_issues)
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("\n\n".join(blocks[item] for item in ordered_issues))
    lines.append("")
    return "\n".join(lines)


def write_issue_markdown(report: Dict[str, Any], base_dir: str, output_path: str = "") -> str:
    path = _issue_output_path(base_dir, output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    start_marker = f"<!-- ctzc14:start:{report['issue']} -->"
    end_marker = f"<!-- ctzc14:end:{report['issue']} -->"
    section = f"{start_marker}\n{_render_issue_section(report)}\n{end_marker}\n"
    content = path.read_text(encoding="utf-8") if path.exists() else ""
    content = _organize_issue_markdown(content, str(report["issue"]), section)
    path.write_text(content, encoding="utf-8")
    return str(path)


def load_issue_matches(
    *,
    base_dir: str,
    issue: str,
    source: str = "sfc",
    notice_url: str = "",
    okooo_driver: str = "local-chrome",
    chrome_port: int = 9222,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """加载指定期次的14场固定场次。

    source="sfc"（默认，推荐）：直接从澳客14场胜负彩专页 m.okooo.com/sfc/ 逐行提取
    期号/联赛/对阵/日期/时间/固定 MatchID，作为唯一真源。专页每行就是体彩官方钦定的
    场次，携带稳定 MatchID，无需按联赛名在热门页导航，从根本杜绝"乱跳到美洲杯"。

    source="notice"：回退到旧的体彩公告解析（不含 MatchID，需按联赛名补缓存）。
    """
    resolved_source = (source or "sfc").strip().lower()
    if resolved_source == "notice":
        payload = parse_issue_notice(issue, notice_url=notice_url)
        payload["source"] = "notice"
        payload["warnings"] = []
        return payload

    sfc = None if force_refresh else _load_sfc_issue_cache(base_dir, issue)
    if not sfc:
        from okooo_fetch_sfc_issue import fetch_sfc_issue

        sfc = fetch_sfc_issue(
            base_dir=base_dir,
            expected_issue=str(issue or "").strip().replace("第", "").replace("期", ""),
            chrome_port=chrome_port,
            allow_fixture_cache_fallback=not force_refresh,
        )
    expected = str(issue or "").strip().replace("第", "").replace("期", "")
    if expected and sfc.get("issue") != expected:
        raise RuntimeError(f"sfc_issue_identity_mismatch: expected={expected}, actual={sfc.get('issue')}")
    if force_refresh and sfc.get("fixture_cache_fallback"):
        raise RuntimeError("sfc_fresh_fixture_table_required")
    matches = [
        {
            "issue": sfc.get("issue"),
            "slot": m.get("slot"),
            "league_name": m.get("league_name"),
            "home_team": m.get("home_team"),
            "away_team": m.get("away_team"),
            "match_date": m.get("match_date"),
            "match_time": m.get("match_time"),
            "match_id": m.get("match_id"),
            "raw_text": m.get("raw_text", ""),
            "sfc_current_odds": _parse_sfc_1x2_odds(m.get("raw_text", "")),
        }
        for m in sfc.get("matches", [])
    ]
    return {
        "issue": sfc.get("issue"),
        "notice_url": sfc.get("source_url"),
        "source": "sfc",
        "match_count": len(matches),
        "matches": matches,
        "warnings": sfc.get("warnings", []),
        "source_access": sfc.get("source_access", {}),
    }


def analyze_issue(
    *,
    base_dir: str,
    issue: str,
    source: str = "sfc",
    notice_url: str = "",
    output_path: str = "",
    force_refresh_odds: bool = True,
    okooo_driver: str = "local-chrome",
    okooo_headed: bool = False,
    chrome_port: int = 9222,
    write_output: bool = True,
) -> Dict[str, Any]:
    issue_payload = load_issue_matches(
        base_dir=base_dir,
        issue=issue,
        source=source,
        notice_url=notice_url,
        okooo_driver=okooo_driver,
        chrome_port=chrome_port,
        force_refresh=force_refresh_odds,
    )
    predictor = DomainPredictor(base_dir=base_dir)

    # source="sfc" 时每场已带固定 MatchID，直接用 MatchID 抓盘，无需按联赛名补缓存。
    # 仅当缺少 MatchID（notice 回退路径）时才走旧的联赛名赛程补缓存。
    needs_schedule_cache = [
        item for item in issue_payload["matches"] if not str(item.get("match_id") or "").strip()
    ]
    if needs_schedule_cache:
        unique_pairs = {(item["league_name"], item["match_date"]) for item in needs_schedule_cache}
        for league_name, match_date in sorted(unique_pairs):
            try:
                _ensure_schedule_cache(base_dir, league_name, match_date)
            except (OSError, subprocess.SubprocessError, URLError):
                continue

    predictions: List[Dict[str, Any]] = []
    success_count = 0
    blocked_count = 0
    error_count = 0

    for match in issue_payload["matches"]:
        require_current_code("fourteen:before_match")
        mode_info = _resolve_mode(match["league_name"])
        match_id = str(match.get("match_id") or "").strip()
        try:
            if mode_info["mode"] == "formal":
                sfc_current_odds = match.get("sfc_current_odds") if isinstance(match.get("sfc_current_odds"), dict) else {}
                current_odds = dict(sfc_current_odds) if sfc_current_odds else None
                if current_odds is not None:
                    current_odds["match_id"] = match_id
                result = predictor.predict_match(
                    home_team=match["home_team"],
                    away_team=match["away_team"],
                    league_code=mode_info["league_code"],
                    match_date=match["match_date"],
                    match_time=match.get("match_time", ""),
                    match_id=match_id,
                    current_odds=current_odds,
                    force_refresh_odds=force_refresh_odds,
                    okooo_driver=okooo_driver,
                    okooo_headed=okooo_headed,
                    analysis_context={
                        "okooo_league_name_override": match.get("league_name", ""),
                        "sfc_issue": issue_payload["issue"],
                        "sfc_slot": match["slot"],
                        "sfc_market_fallback": bool(current_odds),
                    },
                    persist=False,
                )
            else:
                result = predict_lightweight_match(
                    base_dir=base_dir,
                    league_name=mode_info["league_name"],
                    league_code=mode_info["league_code"],
                    home_team=match["home_team"],
                    away_team=match["away_team"],
                    match_date=match["match_date"],
                    match_time=match.get("match_time", ""),
                    match_id=match_id,
                    okooo_driver=okooo_driver,
                    okooo_headed=okooo_headed,
                )
            result["issue"] = issue_payload["issue"]
            result["issue_slot"] = match["slot"]
            result["issue_mode"] = mode_info["mode"]
            result["match_id"] = result.get("match_id") or match_id
            if match.get("sfc_current_odds"):
                result["sfc_market_fallback"] = {
                    "available": True,
                    "source": "sfc_issue_1x2",
                    "raw_text": match.get("raw_text", ""),
                }
            result = _enforce_fourteen_real_market_gate(result)
            apply_selection_policy(result)
            apply_betting_decision(result, base_dir=base_dir)
            result["important_upset_alert"] = build_important_upset_alert(result)
            from domain.publication import validate_for_publication
            validate_for_publication(result)
            _ensure_actuary_persona(result)
            if not result.get("prediction_blocked") and write_output:
                result["external_match_id"] = str(result.get("external_match_id") or match_id).strip()
                result["storage_mode"] = "runtime_only"
                result["archive_only"] = True
                predictor.persist_archive_only_prediction(
                    result,
                    mode_info["league_code"],
                    cache_params={
                        "issue": issue_payload["issue"],
                        "slot": match["slot"],
                        "match_id": match_id,
                    },
                )
            predictions.append({**match, "mode": mode_info["mode"], "result": result})
            if result.get("prediction_blocked"):
                blocked_count += 1
            else:
                success_count += 1
        except Exception as exc:
            error_count += 1
            # 异常场也必须带精算师角色：构造最小结果并统一兜底 persona，保证「所有比赛都带角色」。
            error_result = _ensure_actuary_persona(
                {
                    "issue": issue_payload["issue"],
                    "issue_slot": match["slot"],
                    "issue_mode": mode_info["mode"],
                    "match_id": match_id,
                    "prediction_blocked": True,
                    "blocked_reason": f"prediction_error: {exc}",
                }
            )
            predictions.append(
                {
                    **match,
                    "mode": mode_info["mode"],
                    "error": str(exc),
                    "result": error_result,
                }
            )

    report = {
        "issue": issue_payload["issue"],
        "notice_url": issue_payload.get("notice_url", ""),
        "source": issue_payload.get("source", source),
        "source_access": issue_payload.get("source_access", {}),
        "warnings": issue_payload.get("warnings", []),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "match_count": len(issue_payload["matches"]),
        "success_count": success_count,
        "blocked_count": blocked_count,
        "error_count": error_count,
        "predictions": predictions,
        "pool_portfolios": build_pool_portfolios(predictions),
        "output_path": "",
    }
    if write_output:
        report["output_path"] = write_issue_markdown(report, base_dir=base_dir, output_path=output_path)
    return report


def analyze_issue_as_json(
    *,
    base_dir: str,
    issue: str,
    source: str = "sfc",
    notice_url: str = "",
    output_path: str = "",
    force_refresh_odds: bool = True,
    okooo_driver: str = "local-chrome",
    okooo_headed: bool = False,
    chrome_port: int = 9222,
    write_output: bool = True,
) -> Dict[str, Any]:
    report = analyze_issue(
        base_dir=base_dir,
        issue=issue,
        source=source,
        notice_url=notice_url,
        output_path=output_path,
        force_refresh_odds=force_refresh_odds,
        okooo_driver=okooo_driver,
        okooo_headed=okooo_headed,
        chrome_port=chrome_port,
        write_output=write_output,
    )
    return json.loads(json.dumps(report, ensure_ascii=False))
