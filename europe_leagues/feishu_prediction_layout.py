"""Compact prediction cards; display frozen results without changing decisions."""
import math
import re

from domain.market_water import normalize_water_pair
from domain.totals_settlement import totals_pick
from domain.actuarial_calibration import actuarial_display

KEYS = ("home_win", "draw", "away_win")
LABELS = ("主胜", "平局", "客胜")


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def risk_order(match):
    risk = match.get("upset_potential") or {}
    return (bool(match.get("prediction_blocked")), number(risk.get("index")) or 0)


def block(text):
    return {"tag": "div", "text": {"tag": "lark_md", "content": text}}


def short(text, limit=210):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    text = re.sub(r"历史复盘先按.{1,8}方向匹配0场[；;]", "", text)
    for old, new in (("操作建议为hedge", "建议对冲保护"), ("RAG召回", "检索到"),
                     ("门槛命中", "匹配到"), ("样本已命中", "样本匹配到"), ("封盘", "即盘")):
        text = text.replace(old, new)
    return text if len(text) <= limit else text[:limit].rstrip("；， ") + "…"


def probabilities(data, fallback=None):
    source = data or {}
    values = [number(source.get(k)) for k in KEYS]
    if all(v is not None and 0 <= v <= 1 for v in values) and abs(sum(values) - 1) < .02:
        return values
    if fallback:
        return probabilities(dict(zip(KEYS, (fallback.get(k) for k in LABELS))))
    return None


def probability_text(values):
    return " · ".join(f"{name} **{value:.1%}**" for name, value in zip(LABELS, values)) if values else "概率未提供"


def favorite(values):
    if not values:
        return "未提供"
    index = max(range(3), key=lambda i: values[i])
    return f"{LABELS[index]} {values[index]:.1%}"


def quote(row, keys):
    values = [number(row.get(k)) for k in keys]
    return "/".join(f"{v:.2f}" for v in values) if all(v is not None and v > 0 for v in values) else "未提供"


def market_phase(market, phase, kind):
    row = market.get(phase) or {}
    if kind == "欧赔" or kind == "凯利":
        return quote(row, ("home", "draw", "away"))
    keys = ("home_water", "away_water") if kind == "亚盘" else ("over", "under")
    water = normalize_water_pair(row, keys, market.get("format") or market.get("water_format"))
    prices = "/".join(f"{water[k + '_decimal']:.2f}" for k in keys) if water["available"] else "水位未提供"
    line = row.get("handicap_text") if kind == "亚盘" else row.get("line")
    if line is None and kind == "亚盘":
        line = row.get("handicap_value")
    return f"{line} [{prices}]" if line is not None else "未提供"


def market_tier_text(match):
    """盘口分层 + 单选出手门只读标记，与 SoT 备注同源。"""
    from domain.market_review import build_market_review_snapshot, classify_market_tier
    from domain.favorite_confidence_learner import coefficients_for
    tier = classify_market_tier(build_market_review_snapshot(match), coefficients_for(match.get("match_date")))
    if not tier.get("available"):
        return ""
    pick = "单选热门" if tier.get("single_pick") else "观望（热门隐含<54%，单选不达标）"
    if tier.get("single_pick") and tier.get("strong_single"):
        pick = f"强单选热门（数据置信度 {tier['data_confidence']:.0%}）"
    if tier["tier"] == "B":
        return f"{'🟢' if tier.get('single_pick') else '⚪'} 出手：{pick}（热门隐含 {tier['favorite_prob']:.0%}）"
    icon = "🟢" if tier["tier"] == "A" else "🟡"
    return (f"{icon} 盘口层 {tier['tier']}{tier['label']}：{tier['strategy']}（热门隐含 {tier['favorite_prob']:.0%} · 亚盘 {tier['abs_handicap']:g}）"
            f" · 出手：{pick}")


def match_elements(match, idx, total, builder):
    """One short block per match; the webpage carries supporting detail."""
    from domain.publication import delivery_prediction
    match = delivery_prediction(match)
    return _match_elements(match, idx, total, builder)


def _match_elements(match, idx, total, builder):
    """仅供已完成交付复检的卡片组装器使用。"""
    title = f"**{idx}. {match.get('home_team', '')} vs {match.get('away_team', '')}** · {match.get('match_time') or '时间待核实'}"
    if match.get("candidate_delivery_status") == "complete":
        return [block(title)] + trial_elements(match)
    if match.get("prediction_blocked"):
        failure = match.get("market_fetch_failure") or {}
        return [block(title + "\n**🚫 预测阻断 · 禁止下注**\n" + short(
            failure.get("message") or match.get("blocked_reason") or "真实盘口未通过质量门", 200))]
    values = probabilities(match.get("final_probabilities"), match.get("all_probabilities"))
    risk = match.get("upset_potential") or {}
    alert = match.get("important_upset_alert") or {}
    score = number(risk.get("index"))
    level = risk.get("level", "待核实")
    risk_text = f"{level}风险" + (f" {score:.0f}/100" if score is not None else "")
    decision = "回避" if match.get("market_avoid") else "禁止单选" if alert.get("forbid_single") else "谨慎"
    strategy = alert.get("strategy") or match.get("live_betting_advice") or match.get("market_note") or "保持观望"
    sources = match.get("probability_sources") or {}
    model = probabilities(sources.get("model"))
    market = probabilities(sources.get("market"))
    scores = (match.get("score_probability_audit") or {}).get("top3_absolute") or match.get("top_scores") or []
    candidates = " / ".join(str(item[0]) for item in scores[:3] if isinstance(item, (list, tuple)) and item)
    pick = totals_pick(match.get("over_under") or {})
    ou = "中性，不下注" if pick is None else f"{pick['side']}球 @{pick['line']:g}"
    lines = [
        title, probability_text(values),
        f"**{'🔴' if level in ('高', '极高') else '🟠'} {risk_text} · {decision}**",
        "**应对：" + short(strategy, 160) + "**",
        f"模型 {favorite(model)} · 盘口 {favorite(market)} · 综合 **{match.get('prediction', '未提供')}**",
        f"比分 {candidates or '未提供'} · 大小球 {ou}",
    ]
    tier_line = market_tier_text(match)
    if tier_line:
        lines.insert(3, f"**{tier_line}**")
    draw_lines = actuarial_display({key: match.get(key) for key in (
        "draw_market_model", "draw_condition_observation")}).splitlines()
    lines.extend(line for line in draw_lines if line.startswith(("独立平局模型：", "原盘口平局模型：")))
    lines.extend(paired_odds_lines(match))
    return [block("\n".join(lines))] + ([{"tag": "hr"}] if idx < total else [])


def detailed_match_elements(match, idx, total, builder, *, base_dir=None):
    from domain.publication import delivery_prediction
    match = delivery_prediction(match, base_dir=base_dir)
    home, away = match.get("home_team", ""), match.get("away_team", "")
    clock = match.get("match_time") or "时间待核实"
    elements = [block(f"**{idx}. {home} vs {away}** · {clock}")]
    if match.get("candidate_delivery_status") == "complete":
        return elements + trial_elements(match) + ([{"tag": "hr"}] if idx < total else [])
    if match.get("prediction_blocked"):
        failure = match.get("market_fetch_failure") or {}
        elements.append(block("**🚫 预测阻断 · 禁止下注**\n" + short(
            failure.get("message") or match.get("blocked_reason") or "真实盘口未通过质量门", 350)))
        if idx < total:
            elements.append({"tag": "hr"})
        return elements

    values = probabilities(match.get("final_probabilities"), match.get("all_probabilities"))
    elements.append(block(probability_text(values)))
    risk = match.get("upset_potential") or {}
    alert = match.get("important_upset_alert") or {}
    level, score = risk.get("level", "待核实"), number(risk.get("index"))
    icon = "🔴" if level in ("高", "极高") else "🟠" if level == "中" else "🟢"
    decision = "建议回避" if match.get("market_avoid") else "禁止单选" if alert.get("forbid_single") else "谨慎" if match.get("market_caution") else "按策略保护"
    score_text = f" · 指数{score:g}/100" if score is not None else ""
    strategy = alert.get("strategy") or match.get("live_betting_advice") or match.get("market_note") or "未提供出手策略，保持观望"
    reasons = alert.get("reasons") or (risk.get("risk_breakdown") or {}).get("top_drivers") or risk.get("factors") or []
    elements.append(block(f"**{icon} {level}风险{score_text} · {decision}**\n"
                          f"**应对：{short(strategy, 320)}**\n"
                          + ("信号：" + "；".join(short(r, 90) for r in reasons[:2]) if reasons else "")))
    tier_line = market_tier_text(match)
    if tier_line:
        elements.append(block(f"**{tier_line}**"))
    sources = match.get("probability_sources") or {}
    model = probabilities(sources.get("model"))
    market = probabilities(sources.get("market"))
    elements.append(block(f"模型：{favorite(model)} · 盘口：{favorite(market)}\n"
                          f"**综合：{match.get('prediction', '未提供')}** · {favorite(values)}"))
    paired_lines = paired_odds_lines(match)
    if paired_lines:
        elements.append(block("\n".join(paired_lines)))

    audit = match.get("score_probability_audit") or {}
    scores = audit.get("top3_absolute") or match.get("top_scores") or []
    score_text = []
    for item in scores[:3]:
        if isinstance(item, (list, tuple)) and item:
            probability = number(item[1]) if len(item) > 1 else None
            score_text.append(str(item[0]) + (f" {probability:.1%}" if audit.get("top3_absolute") and probability is not None else ""))
    goals = match.get("expected_goals") or {}
    goal_values = [number(goals.get(k)) for k in ("home", "away")]
    goal_text = (f"\n模型进球均值 λ：{goal_values[0]:.2f}/{goal_values[1]:.2f}（主/客）"
                 if all(v is not None for v in goal_values) else "")
    elements.append(block(("比分绝对概率：" if audit.get("top3_absolute") else "比分候选：")
                          + " · ".join(score_text) + goal_text))

    ou = match.get("over_under") or {}
    pick = totals_pick(ou)
    elements.append(block("**大小球：中性 · 不下注**" if pick is None else
                          f"**大小球：{pick['side']}球 @{pick['line']:g}**"))
    # Keep the shared independent-draw interpretation, without duplicate scores/EV clutter.
    draw_context = {key: match.get(key) for key in ("draw_market_model", "draw_condition_observation")}
    draw_lines = [line for line in actuarial_display(draw_context).splitlines()
                  if line.startswith(("独立平局模型", "原盘口平局模型", "防平观察"))]
    if draw_lines:
        elements.append(block("\n".join(draw_lines)))
    snapshot = match.get("market_snapshot") or {}
    lines = ["**盘口初 → 即**（欧赔/凯利：主·平·客；亚盘：主·客；大小：大·小，小数赔率）"]
    for kind, key in (("欧赔", "欧赔"), ("亚盘", "亚值"), ("大小", "大小球"), ("凯利", "凯利")):
        data = snapshot.get(key) or {}
        initial = market_phase(data, "initial", kind)
        final = market_phase(data, "final", kind)
        lines.append(f"{kind}：{initial} → {final}")
    consensus = (snapshot.get("欧赔") or {}).get("consensus") or {}
    source = "多公司均值" if consensus.get("mode") == "multi_company_consensus" else consensus.get("mode")
    capture = snapshot.get("captured_at") or ((match.get("realtime") or {}).get("okooo") or {}).get("captured_at")
    if source or capture:
        lines.append(f"来源：{source or '未标明'} · 采集：{capture or '未提供'}")
    if match.get("timestamp"):
        lines.append("预测生成：" + str(match["timestamp"]).replace("T", " ")[:19])
    elements.append(block("\n".join(lines)))
    # The legacy narrative also embeds relative score weights: never display them as absolute odds.
    movement = str(match.get("market_change_narrative") or "").split("最可能比分")[0].rstrip("；。 ")
    triaxis = match.get("tri_axis_consistency") or {}
    commentary = [short(movement), short(triaxis.get("note"))]
    commentary = list(dict.fromkeys(x for x in commentary if x))
    if commentary:
        elements.append(block("变盘与资金：" + "\n".join(commentary)))
    history = match.get("retrieved_memory_explanation")
    if history:
        elements.append(block("历史参考：" + short(history, 260)))
    guidance = []
    grade = str(match.get("market_grade") or "")
    if grade:
        line = "泛化" if grade == "specialized" else f"{grade}级"
        primary = match.get("recommended_market")
        secondary = match.get("recommended_secondary_markets") or []
        if primary:
            line += " · 主推 " + builder.MARKET_LABELS.get(primary, primary)
        if secondary:
            line += " · 次选 " + "/".join(builder.MARKET_LABELS.get(k, k) for k in secondary)
        style = match.get("market_style")
        if style:
            line += " · 风格 " + builder.STYLE_LABELS.get(style, style)
        if match.get("market_avoid"):
            line += " · 建议回避"
        elif match.get("market_caution"):
            line += " · 谨慎"
        guidance.append(line)
    elif match.get("market_style"):
        guidance.append("风格 " + builder.STYLE_LABELS.get(match["market_style"], match["market_style"]))
    if match.get("market_note"):
        guidance.append(short(match["market_note"]))
    if guidance:
        elements.append(block("**🧭 市场建议**\n" + "\n".join(guidance)))
    if idx < total:
        elements.append({"tag": "hr"})
    return elements


def paired_odds_lines(match):
    """Same comparison, accepted delta and strategy for every delivery route."""
    paired = (match.get("paired_odds_adjustment") or
              ((match.get("realtime") or {}).get("context_applied") or {}).get("paired_odds_adjustment") or {})
    if not paired:
        return []
    lines = ["对子赔率：" + ("已自动调权" if paired.get("applied") else "参考观察，暂不调权")]
    if paired.get("weighting_mode") == "direct_shrunk_prior_v2":
        lines.append("调权模式：小样本收缩直用；不再等待20/30场，缺真实历史或对照仍不调权")
    for item in paired.get("comparisons", []):
        label = {"home_win": "主胜", "draw": "平局", "away_win": "客胜"}[item["side"]]
        lines.append(f"{label} @{item['price']}：同赛事赛前 {item['pair_matches']} 场 / "
                     f"邻价对照 {item['control_matches']} 场")
    if paired.get("applied"):
        shift = paired["delta_pp"]
        lines.append(f"概率变化：主 {shift['home_win']:+.2f} / 平 {shift['draw']:+.2f} / "
                     f"客 {shift['away_win']:+.2f} 个百分点")
    lines.append("对子应对：" + str(paired.get("strategy") or paired.get("reason")))
    movement = paired.get("asian_movement") or {}
    for item in movement.get("comparisons", []):
        side = {"home": "主队", "away": "客队"}.get(item["side"], item["side"])
        line = item["quoted_handicap"]
        handicap = "平手" if line == 0 else f"{'让' if line < 0 else '受让'}{abs(line):g}球"
        lines.append(f"欧亚联动：{item['company']} {side}@{item['price']} / {handicap}：{item['message']}")
        if "upper_settlements" in item:
            settlement_keys = ("full_win", "half_win", "push", "half_loss", "full_loss")
            upper = "/".join(str(item["upper_settlements"][k]) for k in settlement_keys)
            lower = "/".join(str(item["lower_settlements"][k]) for k in settlement_keys)
            lines.append(f"同联赛/公司/盘线/变动赛前历史 {item['history_matches']} 场"
                         f"（同对子价位 {item['exact_price_matches']} 场）："
                         f"上盘 {upper}；下盘 {lower}（全赢/半赢/走水/半输/全输）")
        if item.get("weight_eligible"):
            delta = item["direction_delta_pp"]
            lines.append(f"欧亚方向残差：同形态 {item['direction_pair_matches']} 场 / "
                         f"同公司同盘线其他形态对照 {item['direction_control_matches']} 场；"
                         f"请求主 {delta['home_win']:+.2f} / 平 {delta['draw']:+.2f} / "
                         f"客 {delta['away_win']:+.2f} 个百分点（实际以综合概率变化为准）")
        note = ("真实胜平负残差参与综合调权，不把下盘赢盘率当对手胜率"
                if item.get("weight_eligible") and paired.get("applied")
                else "此联动观察未迁移胜平负概率")
        lines.append("上下盘应对：" + item["strategy"] + "；" + note)
    return lines


def trial_elements(match):
    """Shared candidate text for CLI-derived cards and screenshot HTML."""
    projection = match["candidate_score_projection"]
    ou = match["over_under"]
    d = ou["distributions"]
    q = ou["quote"]
    shares = f"大 {d['over']['nonpush_stake_share']:.1%} · 小 {d['under']['nonpush_stake_share']:.1%}（排除走水的注额占比）"
    labels = {"same_line_water": "西甲同线水位", "calibration": "德甲均值校准",
              "selected_score_baseline": "原比分均值", "clean_joint": "英超清洗射门联合矩阵"}
    lines = ["**候选自动试运行 · 尚未完成生产验收**",
             probability_text(probabilities(match["final_probabilities"])),
             "综合方向：" + match["prediction"],
             "比分绝对概率：" + projection["display_text"],
             f"大小球 @{ou['line']:g}：{shares}",
             f"方向：{'大' if ou['side'] == 'over' else '小'}球 · {labels.get(ou['arm'], ou['arm'])}",
             f"真实报价 {q['company']}：大 {q['over']:.3f} / 小 {q['under']:.3f}（小数赔率）",
             "风险与应对：研究候选待赛前滚动验收，保持观望。",
             "采集：" + str(match["market_snapshot"].get("captured_at"))]
    lines.extend(paired_odds_lines(match))
    elements = [block("\n".join(lines))]
    snapshot = match["market_snapshot"]
    market_lines = ["**真实三盘初 → 即**"]
    for kind, key in (("欧赔", "欧赔"), ("亚盘", "亚值"), ("大小", "大小球")):
        data = snapshot.get(key) or {}
        market_lines.append(f"{kind}：{market_phase(data, 'initial', kind)} → {market_phase(data, 'final', kind)}")
    elements.append(block("\n".join(market_lines)))
    return elements
