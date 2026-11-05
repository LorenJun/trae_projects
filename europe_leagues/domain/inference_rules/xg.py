"""预期进球规则；状态与可覆写回调由 XgContext 显式声明。"""

from __future__ import annotations
import json
from storage.frozen_inputs import exists, read_text, snapshot_state
from typing import Any, Dict, List, Optional, Tuple, Protocol, Callable
from pathlib import Path


class XgContext(Protocol):
    EXPERIENCE_GATE_BLEND: float
    EXPERIENCE_GATE_DOMINANT_RATE: float
    EXPERIENCE_GATE_ENABLED: bool
    EXPERIENCE_GATE_LEAGUES: set[str]
    EXPERIENCE_GATE_MIN_SAMPLES: int
    EXPERIENCE_GATE_TOP_K: int
    XG_OVERHEAT_ENABLED: bool
    XG_OVERHEAT_LEAGUES: set[str]
    XG_OVERHEAT_MARGIN_THRESHOLD: float
    XG_OVERHEAT_RECENT_N: int
    _XG_TEAM_ALIASES: Any
    _load_team_xg: Callable[..., Any]
    _norm_xg_team: Callable[..., Any]
    _recent_xg_means: Callable[..., Any]
    _team_xg_cache: Dict[Any, Any]
    base_dir: Path
    odds_reference: Any
    postprocess_service: Any


def _norm_xg_team(self: XgContext, name: str) -> str:
    n = (name or "").strip()
    return self._XG_TEAM_ALIASES.get(n, n)


def _load_team_xg(self: XgContext, league_code: str) -> Optional[Dict[str, List[Dict[str, Any]]]]:
    """惰性加载并缓存 <base_dir>/<league>/team_xg_understat.json 的逐场 xG 序列。

    返回 {规范化队名: [按日期升序的逐场 {date, xg_for, xga, ...}]}；
    文件缺失/损坏时缓存 None，后续不再重试。全程不抛异常。
    """
    frozen = snapshot_state()
    cache_key = (league_code, frozen["snapshot_id"]) if frozen else league_code
    if cache_key in self._team_xg_cache:
        return self._team_xg_cache[cache_key]
    data: Optional[Dict[str, List[Dict[str, Any]]]] = None
    try:
        path = self.base_dir / league_code / "team_xg_understat.json"
        if exists(path):
            raw = json.loads(read_text(path, encoding="utf-8"))
            teams = raw.get("teams") or {}
            built: Dict[str, List[Dict[str, Any]]] = {}
            for name, info in teams.items():
                ms = sorted(
                    (info or {}).get("matches") or [],
                    key=lambda m: m.get("date", ""),
                )
                built[self._norm_xg_team(name)] = ms
            data = built or None
    except Exception:
        data = None
    self._team_xg_cache[cache_key] = data
    return data


def _recent_xg_means(
    self: XgContext,
    matches: List[Dict[str, Any]],
    before_date: str,
    n: int,
    team: Optional[str] = None,
) -> Optional[Tuple[float, float]]:
    """取 before_date 之前最近 n 场的 (xg_for 均值, xga 均值)，严格无未来泄漏。"""
    from domain.xg_data import prior_xg_rows
    prior = prior_xg_rows(matches, before_date, team=team)
    if not prior:
        return None
    tail = prior[-n:]
    att = sum(m["xg_for"] for m in tail) / len(tail)
    dfn = sum(m["xga"] for m in tail) / len(tail)
    return att, dfn


def _detect_xg_overheat(
    self: XgContext,
    league_code: str,
    home_team: str,
    away_team: str,
    match_date: str,
    final_prob: Dict[str, float],
    policy: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """xG「过热」降级检测。

    取双方赛前最近 N 场的净 xG（(主攻-客防)-(客攻-主防)）。若这个独立于盘口的
    净 xG 强烈支持当前模型 favorite（同向且量级≥阈值），判定市场/模型对该 favorite
    "反应过度"，标记为低置信/降级（applied=True）。不改方向、不改概率，只打标记，
    由主链据此降级出手。全程 try/except 兜底，异常退化为不介入。
    """
    diag: Dict[str, Any] = {'applied': False, 'reason': 'not_evaluated'}
    try:
        if not self.XG_OVERHEAT_ENABLED:
            diag['reason'] = 'disabled'
            return diag
        if league_code not in self.XG_OVERHEAT_LEAGUES:
            diag['reason'] = 'league_not_enabled'
            return diag
        team_xg = self._load_team_xg(league_code)
        if not team_xg:
            diag['reason'] = 'no_team_xg'
            return diag
        h = self._norm_xg_team(home_team)
        a = self._norm_xg_team(away_team)
        if h not in team_xg or a not in team_xg:
            diag['reason'] = 'team_not_found'
            return diag
        n = int(self.XG_OVERHEAT_RECENT_N)
        rh = self._recent_xg_means(team_xg[h], match_date, n, team=h)
        ra = self._recent_xg_means(team_xg[a], match_date, n, team=a)
        if not rh or not ra:
            diag['reason'] = 'insufficient_history'
            return diag
        h_att, h_def = rh
        a_att, a_def = ra
        margin = (h_att - a_def) - (a_att - h_def)  # 纯净 xG 差（不含主场先验，独立于盘口）

        ranked = self.postprocess_service.rank_outcomes(final_prob)
        # rank_outcomes 返回中文标签（主胜/平局/客胜），映射回英文方向键
        cn2side = {'主胜': 'home_win', '平局': 'draw', '客胜': 'away_win'}
        fav = cn2side.get(ranked[0][0]) if ranked else None  # 'home_win' / 'draw' / 'away_win'
        thr = float((policy or {}).get('xg_overheat_margin_threshold') or self.XG_OVERHEAT_MARGIN_THRESHOLD)
        diag.update({
            'xg_margin': round(float(margin), 4),
            'favorite': fav,
            'threshold': thr,
            'recent_n': n,
        })
        overheat = (
            (fav == 'home_win' and margin > thr) or
            (fav == 'away_win' and margin < -thr)
        )
        if overheat:
            diag['applied'] = True
            diag['reason'] = 'xg_overheat'
        else:
            diag['reason'] = 'not_overheat'
        return diag
    except Exception as exc:  # 绝不影响主链
        diag['applied'] = False
        diag['reason'] = f'error:{type(exc).__name__}'
        return diag


def _apply_experience_gate(
    self: XgContext,
    league_code: str,
    final_prob: Dict[str, float],
    current_odds: Dict[str, Any],
    policy: Optional[Dict[str, Any]] = None,
    match_date: Optional[str] = None,
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    """相似盘口经验概率·高置信闸门。

    独立在历史盘口库里查当前盘口的 top_k 相似场次，取其实际结果发生率
    （经验后验分布）。仅当样本足够多且高度同向时，把最终 1X2 概率向经验
    分布做凸组合并返回 applied=True；否则 applied=False、概率原样返回。

    全程 try/except 兜底：查库异常绝不影响主预测链，退化为"不介入"。
    """
    gate_diag: Dict[str, Any] = {'applied': False, 'reason': 'not_evaluated'}
    try:
        from datetime import date
        cutoff = str(match_date or '')[:10]
        date.fromisoformat(cutoff)
        gate_diag['history_cutoff_exclusive'] = cutoff
        if not self.EXPERIENCE_GATE_ENABLED:
            gate_diag['reason'] = 'disabled'
            return final_prob, gate_diag
        if league_code not in self.EXPERIENCE_GATE_LEAGUES:
            gate_diag['reason'] = 'league_not_enabled'
            return final_prob, gate_diag
        if self.odds_reference is None:
            gate_diag['reason'] = 'no_odds_reference'
            return final_prob, gate_diag

        gate_top_k = int((policy or {}).get('experience_gate_top_k') or self.EXPERIENCE_GATE_TOP_K)
        gate_min_samples = int((policy or {}).get('experience_gate_min_samples') or self.EXPERIENCE_GATE_MIN_SAMPLES)
        gate_dominant_rate = float((policy or {}).get('experience_gate_dominant_rate') or self.EXPERIENCE_GATE_DOMINANT_RATE)
        gate_blend = float((policy or {}).get('experience_gate_blend') or self.EXPERIENCE_GATE_BLEND)

        ref = self.odds_reference.find_similar_matches(
            league_code=league_code,
            current_odds=current_odds,
            top_k=gate_top_k,
            exclude_match_id=current_odds.get('match_id'),
            as_of_date=cutoff,
        )
        gate_diag['support'] = (ref or {}).get('support') or {}
        if gate_diag['support'].get('probability_adjustment_authorized') is not True:
            gate_diag['reason'] = 'similarity_support_unqualified'
            return final_prob, gate_diag
        summary = (ref or {}).get('summary') or {}
        sample_size = int(summary.get('sample_size') or 0)
        rates = summary.get('result_rates') or {}
        gate_diag.update({
            'sample_size': sample_size,
            'result_rates': {k: round(float(v), 4) for k, v in rates.items()},
        })
        gate_diag['policy'] = {
            'top_k': gate_top_k,
            'min_samples': gate_min_samples,
            'dominant_rate': round(gate_dominant_rate, 4),
            'blend_weight': round(gate_blend, 4),
        }
        if sample_size < gate_min_samples or not rates:
            gate_diag['reason'] = 'insufficient_samples'
            return final_prob, gate_diag

        dominant_cn, dominant_rate = max(rates.items(), key=lambda kv: kv[1])
        gate_diag['dominant'] = {'side': dominant_cn, 'rate': round(float(dominant_rate), 4)}
        if dominant_rate < gate_dominant_rate:
            gate_diag['reason'] = 'low_consistency'
            return final_prob, gate_diag

        # 经验分布（中文键 → 引擎概率键）；缺项按 0 处理后重新归一
        cn2en = {'主胜': 'home_win', '平局': 'draw', '客胜': 'away_win'}
        exp = {'home_win': 0.0, 'draw': 0.0, 'away_win': 0.0}
        for cn, en in cn2en.items():
            exp[en] = float(rates.get(cn) or 0.0)
        s = exp['home_win'] + exp['draw'] + exp['away_win']
        if s <= 0:
            gate_diag['reason'] = 'empty_experience_dist'
            return final_prob, gate_diag
        exp = {k: v / s for k, v in exp.items()}

        p_h = float(final_prob.get('home_win') or 0.0)
        p_d = float(final_prob.get('draw') or 0.0)
        p_a = float(final_prob.get('away_win') or 0.0)
        base = p_h + p_d + p_a
        if base <= 0:
            gate_diag['reason'] = 'empty_base_prob'
            return final_prob, gate_diag
        p_h, p_d, p_a = p_h / base, p_d / base, p_a / base

        w = float(gate_blend)
        blended = {
            'home_win': (1 - w) * p_h + w * exp['home_win'],
            'draw': (1 - w) * p_d + w * exp['draw'],
            'away_win': (1 - w) * p_a + w * exp['away_win'],
        }
        bt = blended['home_win'] + blended['draw'] + blended['away_win']
        if bt > 0:
            blended = {k: v / bt for k, v in blended.items()}

        gate_diag.update({
            'applied': True,
            'reason': 'high_confidence',
            'blend_weight': round(w, 4),
            'experience_dist': {k: round(v, 4) for k, v in exp.items()},
            'delta': {
                'home_win': round(blended['home_win'] - p_h, 6),
                'draw': round(blended['draw'] - p_d, 6),
                'away_win': round(blended['away_win'] - p_a, 6),
            },
        })
        return blended, gate_diag
    except Exception as exc:  # 查库异常绝不影响主链
        gate_diag['applied'] = False
        gate_diag['reason'] = f'error:{type(exc).__name__}'
        return final_prob, gate_diag
