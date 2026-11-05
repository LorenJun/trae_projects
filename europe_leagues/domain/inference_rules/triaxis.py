"""三轴诊断规则；状态与可覆写回调由 TriaxisContext 显式声明。"""

from __future__ import annotations
from typing import Any, Dict, List, Optional, Protocol


class TriaxisContext(Protocol):
    """本组规则无实例状态依赖。"""


def compute_tri_axis_consistency(
    final_prob: Optional[Dict[str, Any]],
    over_under: Optional[Dict[str, Any]],
    operation_pattern: Optional[Dict[str, Any]],
    european_odds: Optional[Dict[str, Any]] = None,
    asian_handicap: Optional[Dict[str, Any]] = None,
    kelly: Optional[Dict[str, Any]] = None,
    over_under_odds: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """影子层：汇总方向轴/大小球轴/操盘轴的方向，做一致性与背离检测。

    纯诊断：不修改任何概率。三轴来自同一市场，高度相关，故此处只做
    「同向→标注加强、背离→标注矛盾」的门控，不做加权叠加（避免重复计价）。
    """
    out: Dict[str, Any] = {
        'available': False,
        'direction_axis': None,
        'ou_axis': None,
        'operation_axis': None,
        'market_drift': None,
        'agreement': None,
        'divergence_flags': [],
        'note': None,
    }

    # 方向轴：模型最终 1X2 的领先方向 + 强度（领先优势）
    if isinstance(final_prob, dict):
        probs = {k: float(final_prob.get(k) or 0.0) for k in ('home_win', 'draw', 'away_win')}
        ranked = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)
        if ranked and ranked[0][1] > 0:
            top, second = ranked[0], ranked[1]
            out['direction_axis'] = {
                'lean': top[0],
                'prob': round(top[1], 4),
                'margin': round(top[1] - second[1], 4),
                'decisive': bool(top[0] != 'draw' and (top[1] - second[1]) >= 0.10),
            }

    # 大小球轴：over/under 谁占优 + 强度。
    # 方案A中性场（ou_neutral / stakes_neutral）大小球无 edge、不下注，
    # 这里标记为中性 lean，使其不参与「大胜低进球」背离与「共振看好进攻」判定。
    if isinstance(over_under, dict) and over_under.get('available'):
        ov = over_under.get('over')
        un = over_under.get('under')
        ou_neutral = bool(over_under.get('ou_neutral') or over_under.get('stakes_neutral'))
        if isinstance(ov, (int, float)) and isinstance(un, (int, float)):
            lean = 'neutral' if ou_neutral else ('over' if ov > un else 'under')
            out['ou_axis'] = {
                'lean': lean,
                'neutral': ou_neutral,
                'over': round(float(ov), 4),
                'under': round(float(un), 4),
                'margin': round(abs(float(ov) - float(un)), 4),
                'line': over_under.get('line'),
            }

    # 操盘轴：庄家形态判定（真实/诱导/中性）+ 诱导方向
    if isinstance(operation_pattern, dict):
        verdict = operation_pattern.get('verdict')
        if verdict:
            out['operation_axis'] = {
                'verdict': verdict,
                'luring_side': operation_pattern.get('luring_side'),
                'strength': operation_pattern.get('strength'),
                'pattern_cn': operation_pattern.get('pattern_cn'),
            }
        # 升降盘×水位×欧赔方向 让球方向口诀（透传到研判文本，供临场提示）
        dh = operation_pattern.get('direction_handicap_matrix')
        if isinstance(dh, dict) and dh.get('verdict_dir'):
            out['direction_handicap'] = dh

    # 临场资金轴：封盘热门(最低赔率方)相对开盘的赔率漂移。
    # 经验观测（世界杯 16 场回测）：封盘热门赔率走高(资金离场) → 热门不兑现/爆冷概率显著上升。
    # 纯诊断标记，不改方向/概率；阈值仅作监控基线，样本不足以调参。
    out['market_drift'] = _compute_market_drift(
        european_odds, asian_handicap=asian_handicap, kelly=kelly, over_under_odds=over_under_odds
    )

    dir_ax = out['direction_axis']
    ou_ax = out['ou_axis']
    op_ax = out['operation_axis']
    md_ax = out['market_drift']
    flags: List[str] = []

    # 背离检测 1：操盘判定为「诱导」，且诱导方向正是模型的方向倾向 → 模型可能在跟庄入坑
    if dir_ax and op_ax and op_ax.get('verdict') == 'deceptive':
        luring = op_ax.get('luring_side')
        if luring and luring == dir_ax.get('lean'):
            flags.append('direction_follows_luring_side')

    # 背离检测 2：方向轴判定决定性大胜（非平局且领先显著），但大小球轴偏小球
    #            → 「大胜却低进球」的内在矛盾（强队小胜 or 模型高估某方）
    if dir_ax and ou_ax and dir_ax.get('decisive') and ou_ax.get('lean') == 'under':
        flags.append('decisive_winner_but_low_scoring')

    # 背离检测 3：封盘热门赔率走高（资金临场离场），且模型方向与该热门方向一致
    #            → 我们押的方向正被市场资金抛弃，平局/爆冷风险上升。
    #            质检门控：仅当亚值/凯利共振印证(drift_confidence=high)才触发，
    #            欧赔孤证(low)疑似抓取噪声，降级不报背离。
    if md_ax and md_ax.get('favorite_drifting_out') and dir_ax:
        if (
            md_ax.get('favorite_side') == dir_ax.get('lean')
            and md_ax.get('drift_confidence') == 'high'
        ):
            flags.append('favorite_drifting_out_against_direction')

    # 一致性正向：方向决定性 + 大小球偏大 + 操盘真实 → 三轴共振看好进攻方
    agreement = None
    if dir_ax and ou_ax and op_ax:
        if (
            dir_ax.get('decisive')
            and ou_ax.get('lean') == 'over'
            and op_ax.get('verdict') == 'genuine'
        ):
            agreement = 'aligned_attacking'
        elif flags:
            agreement = 'divergent'
        else:
            agreement = 'mixed'

    out['divergence_flags'] = flags
    out['agreement'] = agreement
    out['available'] = bool(dir_ax or ou_ax or op_ax)
    if flags:
        out['note'] = '；'.join({
            'direction_follows_luring_side': '方向轴与庄家诱导方向一致，警惕跟庄入坑',
            'decisive_winner_but_low_scoring': '方向看决定性胜负但大小球偏小，存在“大胜低进球”矛盾',
            'favorite_drifting_out_against_direction': '封盘热门赔率走高、资金临场离场，且与模型方向同向，平局/爆冷风险上升',
        }.get(f, f) for f in flags)
    elif agreement == 'aligned_attacking':
        out['note'] = '三轴共振：方向、大小球、操盘一致看好进攻方'

    # 综合研判结论：把三轴揉成一句人类可读判断（纯文本输出，不改方向/概率）
    out['verdict_summary'] = _compose_tri_axis_verdict(
        dir_ax, ou_ax, op_ax, agreement, flags, md_ax, out.get('direction_handicap')
    )
    if isinstance(operation_pattern, dict):
        out['market_decision'] = 'insufficient_evidence'
        out['verdict_summary'] += '；盘口手法为经验信号，信市场/反市场收益尚未验证'
    return out


def _compute_market_drift(
    european_odds: Optional[Dict[str, Any]],
    asian_handicap: Optional[Dict[str, Any]] = None,
    kelly: Optional[Dict[str, Any]] = None,
    over_under_odds: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """计算封盘热门(最低赔率方)相对开盘的赔率漂移，并用亚值/凯利做共振质检。纯诊断，不改概率。

    favorite_drifting_out=True 表示封盘热门赔率较开盘上行（资金离场、热门走冷），
    经验上与平局/爆冷正相关；阈值 +0.05 仅作监控基线。

    质检层：欧赔/亚值/凯利数学同源，同向移动仅为报价共振，不能认证真实资金流；可滤掉单家
    欧赔抓取噪声。drift_confidence:
      - high  : 欧赔走冷 + 亚值或凯利同向印证（≥1 个）
      - low   : 欧赔孤证（亚值、凯利均不印证或缺失）—— 疑似抓取噪声，不应触发背离标记
      - n/a   : 欧赔未达阈值，无需质检
    大小球漂移(line/水位)作为独立维度记录，不并入胜负资金共振。
    """
    if not isinstance(european_odds, dict):
        return None
    from domain.market_water import comparable_water_block
    asian_handicap = comparable_water_block(asian_handicap)
    ini = european_odds.get('initial')
    fin = european_odds.get('final')
    if not isinstance(ini, dict) or not isinstance(fin, dict):
        return None

    def _f(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    sides = {}
    for key, lean in (('home', 'home_win'), ('draw', 'draw'), ('away', 'away_win')):
        oi, ofn = _f(ini.get(key)), _f(fin.get(key))
        if oi and ofn and min(oi, ofn) > 1.01:
            sides[lean] = (oi, ofn)
    if not sides:
        return None

    # 封盘热门 = 封盘最低赔率方
    fav_lean = min(sides, key=lambda k: sides[k][1])
    fav_open, fav_close = sides[fav_lean]
    drift = round(fav_close - fav_open, 4)
    threshold = 0.05
    drifting_out = drift > threshold
    steaming_in = drift < -threshold

    out: Dict[str, Any] = {
        'favorite_side': fav_lean,
        'favorite_open': round(fav_open, 4),
        'favorite_close': round(fav_close, 4),
        'drift': drift,
        'threshold': threshold,
        'favorite_drifting_out': drifting_out,
        'favorite_steaming_in': steaming_in,
    }

    # ——共振质检：仅在欧赔达阈值（走冷或进场）时才做交叉印证——
    confirmations: Dict[str, Any] = {}
    if drifting_out or steaming_in:
        expect_out = drifting_out  # True=资金离热门，False=资金进热门

        # 亚值报价代理信号：水位上升不等于已测得资金离场。
        ya_conf = None
        if isinstance(asian_handicap, dict):
            yi = asian_handicap.get('initial') if isinstance(asian_handicap.get('initial'), dict) else {}
            yf = asian_handicap.get('final') if isinstance(asian_handicap.get('final'), dict) else {}
            water_key = 'home_water' if fav_lean == 'home_win' else ('away_water' if fav_lean == 'away_win' else None)
            if water_key:
                wi, wf = _f(yi.get(water_key)), _f(yf.get(water_key))
                if wi is not None and wf is not None:
                    w_drift = round(wf - wi, 4)
                    # 报价升水与赔率走冷同向，不能认证资金方向。
                    ya_conf = {
                        'fav_water_drift': w_drift,
                        'agree': (w_drift > 0) == expect_out and abs(w_drift) >= 0.02,
                    }
        if ya_conf is not None:
            confirmations['asian'] = ya_conf

        # 凯利印证：热门方凯利指数变化。凯利升=庄家让利/资金离场。
        ke_conf = None
        if isinstance(kelly, dict):
            ki = kelly.get('initial') if isinstance(kelly.get('initial'), dict) else {}
            kf = kelly.get('final') if isinstance(kelly.get('final'), dict) else {}
            kkey = {'home_win': 'home', 'draw': 'draw', 'away_win': 'away'}[fav_lean]
            kvi, kvf = _f(ki.get(kkey)), _f(kf.get(kkey))
            if kvi is not None and kvf is not None:
                k_drift = round(kvf - kvi, 4)
                ke_conf = {
                    'fav_kelly_drift': k_drift,
                    'agree': (k_drift > 0) == expect_out and abs(k_drift) >= 0.005,
                }
        if ke_conf is not None:
            confirmations['kelly'] = ke_conf

        agree_count = sum(1 for c in confirmations.values() if c.get('agree'))
        out['confirmations'] = confirmations
        out['confirm_count'] = agree_count
        out['drift_confidence'] = 'high' if agree_count >= 1 else 'low'
    else:
        out['drift_confidence'] = 'n/a'

    # ——大小球漂移：独立维度，仅记录不并入胜负共振——
    if isinstance(over_under_odds, dict):
        oi = over_under_odds.get('initial') if isinstance(over_under_odds.get('initial'), dict) else {}
        ofn = over_under_odds.get('final') if isinstance(over_under_odds.get('final'), dict) else {}
        li, lf = _f(oi.get('line')), _f(ofn.get('line'))
        if li is not None and lf is not None:
            out['ou_line_drift'] = {
                'initial_line': li,
                'final_line': lf,
                'line_drift': round(lf - li, 4),  # 负=降盘(看小)，正=升盘(看大)
            }

    return out


def _compose_tri_axis_verdict(
    dir_ax: Optional[Dict[str, Any]],
    ou_ax: Optional[Dict[str, Any]],
    op_ax: Optional[Dict[str, Any]],
    agreement: Optional[str],
    flags: List[str],
    md_ax: Optional[Dict[str, Any]] = None,
    dir_handicap: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """将方向支持率/大小球支持率/操盘手法融合为一句研判结论。仅供人工参考。"""
    lean_cn = {'home_win': '主胜', 'draw': '平局', 'away_win': '客胜', 'over': '大球', 'under': '小球'}
    verdict_cn = {'deceptive': '诱导盘', 'genuine': '真实盘', 'neutral': '中性盘'}
    dir_handicap_cn = {
        # 口诀方向经两季核验不成立，只描述形态。
        'block_up_home_genuine': '升盘配高水+欧赔热降(形态提示)',
        'lure_up_home_fade': '升盘配高水+欧赔热升(形态提示)',
        'lure_up_hot_death': '升盘配低水(形态提示)',
        'protect_dog_genuine': '降盘配下盘低水+热看衰/冷加注(形态提示)',
        'lure_dog_no_point': '降盘配下盘低水+热加注·防平',
        'block_down_dog_hard': '降盘配下盘高水·防平',
    }

    seg: List[str] = []
    if dir_ax:
        d_lean = lean_cn.get(dir_ax.get('lean'), dir_ax.get('lean'))
        d_prob = float(dir_ax.get('prob') or 0.0)
        d_str = '强' if dir_ax.get('decisive') else ('中' if d_prob >= 0.45 else '弱')
        seg.append(f"方向{d_str}（{d_lean} {d_prob:.0%}）")
    if ou_ax:
        if ou_ax.get('neutral') or ou_ax.get('lean') == 'neutral':
            seg.append("大小球中性（不下注）")
        else:
            o_lean = lean_cn.get(ou_ax.get('lean'), ou_ax.get('lean'))
            o_prob = float(ou_ax.get('over') if ou_ax.get('lean') == 'over' else ou_ax.get('under') or 0.0)
            seg.append(f"大小球倾向{o_lean}（{o_prob:.0%}）")
    if op_ax and op_ax.get('verdict'):
        seg.append(f"操盘{verdict_cn.get(op_ax.get('verdict'), op_ax.get('verdict'))}")
    if isinstance(dir_handicap, dict) and dir_handicap.get('verdict_dir'):
        dh_cn = dir_handicap_cn.get(dir_handicap.get('verdict_dir'))
        if dh_cn:
            seg.append(f"让球口诀[{dh_cn}]")
    if md_ax and md_ax.get('favorite_drifting_out'):
        fav = lean_cn.get(md_ax.get('favorite_side'), md_ax.get('favorite_side'))
        seg.append(f"临场资金离场（{fav}封盘走冷 {md_ax.get('drift'):+.3f}）")
    if not seg:
        return None

    if 'favorite_drifting_out_against_direction' in flags:
        conclusion = '模型方向正被市场资金临场抛弃，热门走冷——平局/爆冷风险上升，方向需打折'
    elif 'direction_follows_luring_side' in flags:
        conclusion = '方向与庄家诱导同向，方向判断需打折，警惕反向爆冷'
    elif 'decisive_winner_but_low_scoring' in flags:
        conclusion = '方向可信，但“强势胜方+偏小球”自相矛盾——强队大胜多伴随多入球，重点警惕小球误判'
    elif agreement == 'aligned_attacking':
        conclusion = '三轴共振看好进攻方，方向与进球预期一致，综合可信度高'
    elif agreement == 'mixed':
        conclusion = '三轴无明显矛盾，可按模型方向参考'
    else:
        conclusion = '信号不足，按模型方向谨慎参考'

    return '；'.join(seg) + ' ⇒ ' + conclusion

