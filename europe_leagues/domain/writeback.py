"""模块说明：负责把预测结果写回当前赛季 teams md 等文本事实源。"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from runtime.match_ids import first_valid_external_match_id
from storage.teams_md import TeamsMarkdownStore
from domain.score_projection import project_scores_for_side
from domain.upset_alert import normalize_important_upset_alert


def _normalize_team_name(value: str) -> str:
    return (value or '').strip().replace(' ', '')


def _safe_float(value: Any) -> float | None:
    try:
        return float(value)
    except Exception:
        return None


def resolve_prediction_summary(prediction: Dict[str, Any]) -> tuple[str, float]:
    final_probabilities = prediction.get('final_probabilities')
    if isinstance(final_probabilities, dict):
        ranked = [
            ('主胜', _safe_float(final_probabilities.get('home_win')) or 0.0),
            ('平局', _safe_float(final_probabilities.get('draw')) or 0.0),
            ('客胜', _safe_float(final_probabilities.get('away_win')) or 0.0),
        ]
        ranked.sort(key=lambda item: item[1], reverse=True)
        if ranked and ranked[0][1] > 0:
            return ranked[0][0], float(ranked[0][1])

    all_probabilities = prediction.get('all_probabilities')
    if isinstance(all_probabilities, dict):
        ranked = [
            ('主胜', _safe_float(all_probabilities.get('主胜')) or 0.0),
            ('平局', _safe_float(all_probabilities.get('平局')) or 0.0),
            ('客胜', _safe_float(all_probabilities.get('客胜')) or 0.0),
        ]
        ranked.sort(key=lambda item: item[1], reverse=True)
        if ranked and ranked[0][1] > 0:
            return ranked[0][0], float(ranked[0][1])

    return str(prediction.get('prediction') or '平局').strip() or '平局', _safe_float(prediction.get('confidence')) or 0.0


def _sanitize_note_fragment(value: Any) -> str:
    text = str(value or '').replace('|', '/').strip()
    text = re.sub(r'\s+', ' ', text)
    text = text.strip(' ;；,/')
    missing_right_paren = text.count('(') - text.count(')')
    if missing_right_paren > 0:
        text = text.rstrip(' /,;；') + (')' * missing_right_paren)
    return text.strip(' ;；,/')


def _filter_score_candidates(raw_scores: Any, prediction_text: str, limit: int | None = None) -> List[str]:
    score_parts: List[str] = []
    for raw_part in str(raw_scores or '').split('/'):
        score = raw_part.strip()
        if not score or not re.match(r'^\d+-\d+$', score):
            continue
        if score in score_parts:
            continue
        score_parts.append(score)
        if limit is not None and len(score_parts) >= limit:
            break
    return score_parts


def _align_score_candidates_to_prediction(score_parts: List[str], prediction_text: str, limit: int = 3) -> List[str]:
    """最终写回兜底：保证预测方向与比分候选口径一致。

    复盘发现低置信/盘口口诀修正后可能出现「预测:平局，但比分仍全是单边胜」的历史残留，
    这里在写回层做最后一道防线：平局方向必须以平局比分开头。

    注意（2026-08-24 方案 A）：本函数的「主胜/客胜方向硬切」会砍掉平局比分，曾导致滚动记忆
    的「比分:」与模型最可能比分（网页主 chip / 临场预测）不一致，故 format_score_ou_note 已
    不再调用它。保留仅供 normalize_existing_prediction_note 等历史文本归一化按需复用；
    请勿在「新写入」路径重新接入方向硬切，否则会再次引入三处口径分歧。
    """
    cleaned = [str(score).strip() for score in (score_parts or []) if str(score).strip()]
    if prediction_text == '平局':
        draw_scores = [score for score in cleaned if re.match(r'^(\d+)-(\d+)$', score) and score.split('-')[0] == score.split('-')[1]]
        preferred = next((score for score in ['1-1', '0-0', '2-2', '3-3'] if score in draw_scores), None)
        if preferred is None:
            preferred = '1-1'
        rest = [score for score in cleaned if score != preferred]
        cleaned = [preferred] + rest
    elif prediction_text == '主胜':
        cleaned = [score for score in cleaned if re.match(r'^(\d+)-(\d+)$', score) and int(score.split('-')[0]) > int(score.split('-')[1])]
    elif prediction_text == '客胜':
        cleaned = [score for score in cleaned if re.match(r'^(\d+)-(\d+)$', score) and int(score.split('-')[0]) < int(score.split('-')[1])]
    out: List[str] = []
    for score in cleaned:
        if score not in out:
            out.append(score)
        if len(out) >= limit:
            break
    return out


def normalize_existing_prediction_note(note: str) -> str:
    text = str(note or '').strip()
    if not text or '预测:' not in text:
        return text

    prediction_match = re.search(r'预测:(主胜|平局|客胜)', text)
    prediction_label = prediction_match.group(1) if prediction_match else ''

    def _replace_score_fragment(match: re.Match[str]) -> str:
        filtered = _filter_score_candidates(match.group(1), prediction_label)
        return f"比分:{'/'.join(filtered)}" if filtered else '比分:-'

    text = re.sub(r'比分:([0-9]+-[0-9]+(?:/[0-9]+-[0-9]+)*)', _replace_score_fragment, text)

    def _replace_case_fragment(match: re.Match[str]) -> str:
        hint = _sanitize_note_fragment(match.group(1))
        return f'案例:{hint}' if hint else ''

    text = re.sub(r'案例:(.+?)(?=(?: 动态调权:| MatchID:|；赛果:|；复盘:|$))', _replace_case_fragment, text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def format_upset_note(upset: Any) -> str:
    if isinstance(upset, str):
        return f"爆冷:{_sanitize_note_fragment(upset) or '-'}".strip()
    if not isinstance(upset, dict):
        return '爆冷:-'

    level = _sanitize_note_fragment(upset.get('level')) or '-'
    idx = upset.get('index')
    idx_text = f"({int(round(float(idx)))})" if isinstance(idx, (int, float)) else ''
    parts = [f'爆冷:{level}{idx_text}']

    motivation_risk = upset.get('motivation_risk')
    if isinstance(motivation_risk, dict) and motivation_risk.get('available'):
        factors = motivation_risk.get('factors') or []
        if isinstance(factors, list) and factors:
            compact = ';'.join(_sanitize_note_fragment(item) for item in factors[:2] if _sanitize_note_fragment(item))
            if compact:
                parts.append(f'战意:{compact}')
        pressure_side = str(motivation_risk.get('pressure_side') or '').strip()
        if pressure_side in {'home', 'away'} and not any(part.startswith('战意方:') for part in parts):
            side_label = '主队' if pressure_side == 'home' else '客队'
            parts.append(f'战意方:{side_label}')

    mismatch = upset.get('handicap_strength_mismatch')
    if isinstance(mismatch, dict) and mismatch.get('mismatch_detected'):
        mismatch_level = (mismatch.get('mismatch_level') or '').strip() or '是'
        parts.append(f'错配:{mismatch_level}')
        suggestion = (mismatch.get('suggested_outcome') or '').strip()
        if suggestion:
            parts.append(f'建议:{suggestion}')
        factors = mismatch.get('warning_factors') or []
        if isinstance(factors, list) and factors:
            compact = ';'.join(_sanitize_note_fragment(item) for item in factors[:2] if _sanitize_note_fragment(item))
            if compact:
                parts.append(f'因子:{compact}')

    knowledge = upset.get('case_knowledge')
    if isinstance(knowledge, dict) and knowledge.get('available'):
        hint = _sanitize_note_fragment(knowledge.get('hint'))
        if hint:
            parts.append(f'案例:{hint}')

    return ' '.join(parts).strip()


def format_important_upset_note(alert: Any) -> str:
    if not isinstance(alert, dict):
        return ''
    normalized = normalize_important_upset_alert(alert)
    if not normalized.get('available'):
        return ''
    severity = _sanitize_note_fragment(normalized.get('severity')) or '中'
    strategy = _sanitize_note_fragment(normalized.get('recommended_cover') or normalized.get('strategy'))
    if strategy:
        return f'冷门应对:{severity}:{strategy[:48]}'
    return f'冷门应对:{severity}'


def format_score_ou_note(prediction: Dict[str, Any]) -> str:
    prediction_text, _ = resolve_prediction_summary(prediction)
    # 方案 A（统一口径）：滚动记忆的「比分:」与网页主 chip / 临场预测同源，
    # 一律取模型概率序 top_scores 的 Top-3，且不做方向硬切——
    # 方向硬切（_align_score_candidates_to_prediction）会在客胜/主胜时砍掉平局比分，
    # 导致「记忆比分」与模型最可能比分不一致，甚至把本可命中的比分记成未命中，污染 review-learning。
    # 仅当模型未产出 top_scores 时，才回退到盘口方向投影 project_scores_for_side。
    score_parts: List[str] = []
    top_scores = prediction.get('top_scores') or []
    if isinstance(top_scores, list) and top_scores:
        score_parts = _filter_score_candidates(
            '/'.join(str(item[0]).strip() for item in top_scores if isinstance(item, (list, tuple)) and item),
            prediction_text,
            limit=3,
        )
    if not score_parts:
        projected = project_scores_for_side(prediction)
        if projected:
            score_parts = _filter_score_candidates(
                '/'.join(str(sc).strip() for sc, _ in projected if sc),
                prediction_text,
                limit=3,
            )
    score_note = f"比分:{'/'.join(score_parts)}" if score_parts else ''

    over_under = prediction.get('over_under') or {}
    over_under_note = ''
    if isinstance(over_under, dict):
        line = over_under.get('line')
        over_prob = over_under.get('over')
        under_prob = over_under.get('under')
        if over_under.get('stakes_neutral'):
            # 动机扭曲场次：大小球单边不可信，降级为"中性/不建议"。
            if isinstance(line, (int, float)):
                over_under_note = f'大小:中性{line:g}(动机扭曲)'
            else:
                over_under_note = '大小:中性(动机扭曲)'
        elif over_under.get('ou_neutral'):
            # 大小球转中性：方案 A 恒定中性(无 edge) 或证据不足，均不给单边方向。
            neutral_tag = '不下注' if over_under.get('neutral_reason') == 'ou_neutral_policy' else '证据不足'
            if isinstance(line, (int, float)):
                over_under_note = f'大小:中性{line:g}({neutral_tag})'
            else:
                over_under_note = f'大小:中性({neutral_tag})'
        elif isinstance(line, (int, float)) and isinstance(over_prob, (int, float)) and isinstance(under_prob, (int, float)):
            # 大小球 side 边界口径统一（2026-08-24）：与 result_manager / persistence / rag_store
            # 一致采用严格 `>`，over==under 的边界场次归「小」，避免各输出面在边界得出相反结论。
            side = '大' if over_prob > under_prob else '小'
            over_under_note = f'大小:{side}{line:g}({max(over_prob, under_prob):.2f})'

    total_goals_note = ''
    total_goals = prediction.get('total_goals') or {}
    if isinstance(total_goals, dict) and total_goals.get('available'):
        top_totals = total_goals.get('top_totals') or []
        parts = []
        for item in top_totals[:2]:
            if not isinstance(item, dict):
                continue
            total = item.get('total')
            prob = item.get('prob')
            if total is None or prob is None:
                continue
            try:
                parts.append(f'{total}({float(prob):.2f})')
            except Exception:
                continue
        if parts:
            tail_key = total_goals.get('tail_bucket')
            tail_prob = None
            buckets = total_goals.get('buckets') or {}
            if isinstance(buckets, dict) and tail_key in buckets:
                try:
                    tail_prob = float(buckets.get(tail_key))
                except Exception:
                    tail_prob = None
            tail = f' {tail_key}({tail_prob:.2f})' if isinstance(tail_prob, float) else ''
            total_goals_note = f"进球数:{'/'.join(parts)}{tail}"

    stake_note = ''
    staking = prediction.get('staking') or {}
    recommended = staking.get('recommended') if isinstance(staking, dict) else None
    if isinstance(recommended, dict):
        fraction = recommended.get('fraction')
        if isinstance(fraction, (int, float)) and fraction > 0:
            stake_note = f'仓位:{fraction:.0%}'

    return ' '.join(part for part in (score_note, over_under_note, total_goals_note, stake_note) if part).strip()


def strip_existing_prediction_fragments(note: str) -> str:
    if not note:
        return ''
    base = note
    if '预测:' in base:
        base = base.split('预测:')[0]
    base = re.sub(r'预测\s*(主胜|平局|客胜)\s*[✅❌]?', '', base)
    base = re.sub(r'\s+', ' ', base).strip()
    return base.rstrip('；; /／').strip()


def build_prediction_note(prediction: Dict[str, Any]) -> str:
    prediction_text, confidence = resolve_prediction_summary(prediction)
    # DOUBLE_CHANCE(爆冷≥90) 改判：决策链只重排了 ranked_probabilities（result['prediction']
    # 已是双选主选方向），但概率数值未动，故 resolve_prediction_summary 的 argmax 仍指向被
    # 改判掉的强队胜。这里让备注方向以最终改判为准，并追加 `双选:平/客` 并集 token，
    # 使计分按「弱队不败」双选口径命中。未触发场（applied=False）零变化。
    double_chance_note = ''
    dc = prediction.get('double_chance')
    if isinstance(dc, dict) and dc.get('applied'):
        override_side = str(prediction.get('prediction') or '').strip()
        if override_side in ('主胜', '平局', '客胜'):
            prediction_text = override_side
        label_to_short = {'主胜': '主', '平局': '平', '客胜': '客'}
        shorts = []
        for label in (dc.get('double_chance') or []):
            short = label_to_short.get(str(label).strip())
            if short and short not in shorts:
                shorts.append(short)
        if shorts:
            double_chance_note = f"双选:{'/'.join(shorts)}"
    # 德甲大球 EV 影子标记（只读）：离线跨赛季验证 over-only 子集 edge≥+0.02 为正 ROI，
    # 以 `大球EV:+0.06@3.0` token 写回 SoT，供日报追踪其后验命中/ROI；不改方向、不计入 argmax。
    ou_ev_note = ''
    ou_ev = prediction.get('ou_ev_signal')
    if isinstance(ou_ev, dict) and ou_ev.get('applied'):
        edge = _safe_float(ou_ev.get('edge_over'))
        line = _safe_float(ou_ev.get('line'))
        if edge is not None and line is not None:
            ou_ev_note = f'大球EV:{edge:+.2f}@{line:g}'
    score_ou_note = format_score_ou_note(prediction)
    upset_note = format_upset_note(prediction.get('upset_potential'))
    important_upset_note = format_important_upset_note(prediction.get('important_upset_alert'))
    # 盘口分层只读标记：A 稳胆 / C 防冷（B 常规不写，避免备注膨胀）
    from domain.market_review import build_market_review_snapshot, classify_market_tier
    from domain.favorite_confidence_learner import coefficients_for
    tier = classify_market_tier(build_market_review_snapshot(prediction),
                                coefficients_for(prediction.get('match_date')))
    if tier.get('available') and tier['tier'] != 'B':
        important_upset_note = f"{important_upset_note} 盘口层:{tier['tier']}{tier['label']}:{tier['strategy']}".strip()
    if tier.get('available'):
        pick = ('强单选热门' if tier.get('strong_single') else '单选热门') if tier['single_pick'] else '观望'
        important_upset_note = f"{important_upset_note} 出手:{pick}".strip()
    applied_weights = prediction.get('applied_model_weights')
    match_id = (
        first_valid_external_match_id(
            prediction.get('external_match_id'),
            prediction.get('match_id'),
        )
        or str(prediction.get('internal_match_id') or '').strip()
        or str(prediction.get('teams_match_id') or '').strip()
        or str(prediction.get('match_id') or '').strip()
    )
    match_id_note = f'MatchID:{match_id}' if match_id else ''
    dyn = ''
    if isinstance(applied_weights, dict) and 'has_enough_samples' in applied_weights:
        dyn = '动态调权:已生效' if applied_weights.get('has_enough_samples') else '动态调权:样本不足'
    narrative = str(prediction.get('market_change_narrative') or '').strip()
    # 备注内联，去掉分句分隔符里的换行风险并限长，避免撑爆单行备注
    narrative = re.sub(r'\s+', '', narrative)
    narrative_note = f'解读:{narrative[:120]}' if narrative else ''
    stakes_note = ''
    stakes = prediction.get('stakes_scenario')
    if isinstance(stakes, dict) and stakes.get('distortion'):
        summary = _sanitize_note_fragment(stakes.get('summary')) or '动机扭曲'
        stakes_note = f'情景:{summary}'
    return f"预测:{prediction_text} 信心:{confidence:.2f}{(' ' + double_chance_note) if double_chance_note else ''}{(' ' + ou_ev_note) if ou_ev_note else ''} {score_ou_note} {upset_note}{(' ' + important_upset_note) if important_upset_note else ''}{(' ' + stakes_note) if stakes_note else ''}{(' ' + dyn) if dyn else ''}{(' ' + match_id_note) if match_id_note else ''}{(' ' + narrative_note) if narrative_note else ''}".strip()


def update_teams_md_prediction_notes(
    teams_path: str,
    predictions: List[Dict[str, Any]],
    match_date: Optional[str] = None,
    update_completed: bool = False,
) -> int:
    try:
        with open(teams_path, 'r', encoding='utf-8') as f:
            lines = f.read().splitlines(True)
    except Exception:
        return 0

    prediction_index = {}
    for prediction in predictions:
        home = _normalize_team_name(str(prediction.get('home_team') or ''))
        away = _normalize_team_name(str(prediction.get('away_team') or ''))
        date = str(prediction.get('match_date') or match_date or '').strip()
        if home and away and date:
            prediction_index[(date, home, away)] = prediction

    changed = 0
    out_lines = []
    for line in lines:
        if not line.lstrip().startswith('|'):
            out_lines.append(line)
            continue
        raw = line.strip('\n')
        if raw.count('|') < 6:
            out_lines.append(line)
            continue
        cells = [cell.strip() for cell in raw.strip().strip('|').split('|')]
        if len(cells) != 6:
            out_lines.append(line)
            continue
        date, _time, home, score, away, note = cells
        prediction = prediction_index.get((date, _normalize_team_name(home), _normalize_team_name(away)))
        current_note = normalize_existing_prediction_note(note)

        score_completed = bool(re.match(r'^\d+\s*-\s*\d+$', score or ''))
        if prediction and (update_completed or not score_completed):
            merged = strip_existing_prediction_fragments(current_note).rstrip('；; ').strip()
            replay_suffix_match = re.search(r'(复盘[:：].*)$', current_note)
            replay_suffix = replay_suffix_match.group(1).strip() if replay_suffix_match else ''
            pred_note = build_prediction_note(prediction)
            current_note = f'{merged}；{pred_note}' if merged else pred_note
            if replay_suffix and replay_suffix not in current_note:
                current_note = f'{current_note}；{replay_suffix}'
            current_note = normalize_existing_prediction_note(current_note)

        if current_note == note:
            out_lines.append(line)
            continue
        cells[5] = current_note
        out_lines.append('| ' + ' | '.join(cells) + ' |\n')
        changed += 1

    if changed:
        try:
            with open(teams_path, 'w', encoding='utf-8') as f:
                f.writelines(out_lines)
        except Exception:
            return 0
    return changed


def update_teams_md_with_enhanced_predictions(teams_path: str, match_date: str, predictions: List[Dict[str, Any]]) -> int:
    return update_teams_md_prediction_notes(teams_path, predictions, match_date=match_date)


class TeamsWritebackGateway:
    def __init__(self, base_dir: Optional[str] = None):
        self.store = TeamsMarkdownStore(base_dir)

    def teams_file_path(self, league_code: str) -> str:
        return self.store.path_for_league(league_code)

    def write_predictions(self, league_code: str, match_date: str, predictions: List[Dict[str, Any]]) -> int:
        from domain.publication import validate_for_publication
        for prediction in predictions:
            validate_for_publication(prediction)
        eligible = [prediction for prediction in predictions if not prediction.get("prediction_blocked")]
        return update_teams_md_with_enhanced_predictions(self.teams_file_path(league_code), match_date, eligible)

    def write_prediction(self, league_code: str, prediction: Dict[str, Any]) -> int:
        return self.write_predictions(league_code, str(prediction.get("match_date") or ""), [prediction])
