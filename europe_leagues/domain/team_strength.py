"""模块说明：负责球队强度、球员状态与伤停可用性的分析。"""

from __future__ import annotations
from storage.frozen_inputs import exists, glob as frozen_glob, open

import glob
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Tuple

from runtime.cache import PredictionCache
from domain.league_model_profile import LeagueModelProfileResolver
from domain.features import LeagueOverUnderLearning
from collectors.aliasing import load_team_alias_map, normalize_team_name

logger = logging.getLogger(__name__)


def _observed_strength(function):
    """实际文件与参数观察只用于审计，不能自报all_inputs_bound获得生产资格。"""
    from functools import wraps
    from inspect import signature

    @wraps(function)
    def wrapped(self, *args, **kwargs):
        from storage.frozen_inputs import observe_reads, snapshot_state
        from storage.revisions import digest
        parameters = signature(function).bind(self, *args, **kwargs)
        parameters.apply_defaults()
        inputs = {key: value for key, value in parameters.arguments.items() if key != "self"}
        with observe_reads() as trace:
            result = function(self, *args, **kwargs)
        result = dict(result)
        result["feature_provenance"] = {
            "transform_version": "team_strength_observed_v1", "all_inputs_bound": False,
            "parameters_hash": digest(inputs), "parameters": inputs,
            "file_inputs": trace["files"], "file_inputs_hash": digest(trace["files"]),
            "read_gaps": sorted(set(trace["gaps"])),
            "snapshot_id": (snapshot_state() or {}).get("snapshot_id"),
            "missing_reason": "native_fact_alias_and_registered_transform_bindings_required",
        }
        return result
    return wrapped


class TeamStrengthService:
    # 队级真实 xG/xGA 融合权重（per-league 隔离）。0 表示保持原有分位映射不动。
    # w>0 时：attack 由 xG-for 相对联赛均值的比值驱动，defense 由 xGA 相对联赛均值
    # 的比值倒置驱动（xGA 越高防守越差→defense 系数越大→对手 λ 越高），与百分位
    # 映射做凸组合 base*(1-w) + xg_factor*w。权重通过 sweep_team_xg_lambda.py 选型，
    # 硬约束 1X2 不回退，目标比分 Top-3。缺 xG 或样本不足时自动回退纯分位，不引噪声。
    #
    # v3.4 选型（2026-07-21，understat 队级 xG/xGA + final 口径全量 sweep）：
    #   bundesliga=0.25：1X2 56.5→63.0%(+6.5pp)、平局召回 45.5→63.6%(+18pp)、
    #     ROI +22.7→+46.5%、修复主胜亏损方向(-7.4→+6.4%)，比分 Top-3 持平(28.3%)。
    #     稳定平台 0.2~0.3。机制：真实 xGA 让强队防守/弱队漏防被正确区分，破 attack==defense 拍平。
    #   la_liga/premier_league=0：xG 与已有近期λ(0.20/0.35)双重计入进球量级，1X2 回退 -4~6pp，拒绝。
    #   ligue_1=0：Top-3 变动为同分位换手噪声(±1 场)、无稳定增益，不加旋钮。
    #   serie_a 当前 live profile 取 0.25：不是因为 xG 单独显著抬 1X2，而是与 0.25 的近期 λ 联合画像
    #     在当前正式链上更稳；真实收益主要来自后处理中的意甲浅盘/防平桥接，而非单独扩大 xG 权重。
    #   —— 验证 v3.2 结论：xG 恰好只在近期λ=0 的德甲见效（其瓶颈在队力矩阵而非 λ 波动）。
    XG_STRENGTH_WEIGHT = 0.0
    XG_STRENGTH_WEIGHT_BY_LEAGUE: Dict[str, float] = {
        'world_cup': 0.0,
        'serie_a': 0.0,
        'la_liga': 0.0,
        'premier_league': 0.0,
        'bundesliga': 0.25,
        'ligue_1': 0.0,
    }
    # xG 相对联赛均值的比值截断，防止极端样本把 λ 拉爆。
    XG_FACTOR_MIN = 0.6
    XG_FACTOR_MAX = 1.6
    # 队级 xG 至少需要这么多场历史才采信，否则回退纯分位。
    XG_MIN_MATCHES = 5

    # ---- 伤病/停赛对攻防的折减（per-league 可覆盖）----
    # 语义：按位置组（进攻位/防守位）用「出场时间份额」衡量缺阵球员对球队的重要度，
    # 再按 weight 折算成攻/防修正。进攻位缺阵 → 压 attack（本队 λ 降）；防守位缺阵
    # → 抬 defense（defense 在 λ 公式里是乘到对手 λ 上的“漏球系数”，越高对手进越多，
    # 各强度来源统一此约定，故方向对所有来源一致）。weight 可理解为“整条位置组核心
    # 全部缺阵时的最大折减比例”，实际按缺阵出场时间份额线性缩放。
    # 无伤停数据的联赛缺阵份额恒为 0 → 折减为 0（零回归）。
    INJURY_IMPACT_WEIGHT = 0.18
    INJURY_IMPACT_WEIGHT_BY_LEAGUE: Dict[str, float] = {}
    INJURY_ATTACK_POSITIONS = ('前锋', '中场')
    INJURY_DEFENSE_POSITIONS = ('后卫', '门将')
    # 单侧折减硬上限，防脏数据把 λ 打崩。
    INJURY_MAX_PHASE_PENALTY = 0.15
    # 出场时间缺失但确有出场记录时的最小重要度基线（分钟），避免关键人被完全忽略。
    INJURY_MIN_MINUTES_BASELINE = 45.0
    # 伤停记录新鲜度上限（天）：缺阵球员的 last_updated 距比赛/预测日超过此值即视为
    # 过期不采信——避免把上赛季旧伤当“当前伤停”静默注入（球员早已康复/换人）。
    # 这是「当前伤病」语义的硬约束：宁可零回归，也不注入过期脏数据。
    INJURY_MAX_DATA_AGE_DAYS = 45.0
    # okooo 阵容(form.php)「预计伤停」逐球员名单：全联赛通用、按 MatchID 驱动的**当前**
    # 缺阵真实源，天然新鲜（就是当日盘口页），故豁免 last_updated 新鲜度闸。okooo 名字
    # 多为简体/繁体中文（或拉丁「姓, 名」），本地 roster 名字语言不一，故用多形态归一
    # 后做「一方包含另一方」的宽松匹配来找回位置与出场时间。匹配不到的高价缺阵按身价
    # 兜底折减，绝不静默丢弃。'疑'(doubtful) 有出场概率，不计整场缺阵（与实时通道一致）。
    OKOOO_INJURY_STATUSES = ('injured', 'suspended')
    # okooo 缺阵球员匹配不到本地 roster 时，用身价份额兜底折减的量纲缩放系数。
    # 缺阵身价 / 该位置组（或全队）总身价 → 折减份额，再乘 INJURY_IMPACT_WEIGHT。
    OKOOO_UNMATCHED_VALUE_WEIGHT = 1.0

    def __init__(self, base_dir: Optional[str] = None, profile_resolver: Optional[LeagueModelProfileResolver] = None):
        self.base_dir = base_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.cache = PredictionCache()
        self._national_strength: Optional[Dict[str, Any]] = None
        self._club_strength: Optional[Dict[str, Dict[str, Any]]] = None
        self._team_xg: Dict[str, Optional[Dict[str, Any]]] = {}
        self.profile_resolver = profile_resolver or LeagueModelProfileResolver(self.base_dir)

    def _load_national_strength(self) -> Dict[str, Any]:
        """加载国家队强度兜底表（FIFA 分档近似），只读一次并缓存。"""
        from storage.frozen_inputs import observed_reads, snapshot_state
        if self._national_strength is not None and not (snapshot_state() or observed_reads() is not None):
            return self._national_strength
        table: Dict[str, Any] = {}
        path = os.path.join(self.base_dir, 'data', 'national_team_strength.json')
        try:
            if exists(path):
                with open(path, 'r', encoding='utf-8') as handle:
                    raw = json.load(handle)
                table = {k: v for k, v in raw.items() if not k.startswith('_')}
        except Exception as exc:
            logger.warning('加载国家队强度兜底表失败: %s', exc)
        self._national_strength = table
        return table

    def _national_fallback_strength(self, team_name: str) -> Optional[Dict[str, Any]]:
        """无球员数据时，尝试用国家队强度兜底表给出差异化强度。"""
        entry = self._load_national_strength().get(team_name)
        if not isinstance(entry, dict):
            return None
        strength_val = float(entry.get('strength', 50.0))
        # 防守基线按实力倒置：乘法型 λ 公式为 home.attack * away.defense，
        # 因此 defense 必须随实力下降（强队防守稳→对手少进球，弱队漏→对手多进球），
        # 否则强弱悬殊场的主客 λ 会被乘法交叉抵消成对称值，打不出大比分。
        defense = max(0.5, min(1.5, 0.85 + (50.0 - strength_val) / 42.0 * 0.46))
        return {
            'team': team_name,
            'strength': strength_val,
            'attack': float(entry.get('attack', 1.0)),
            'defense': defense,
            'injured_count': 0,
            'suspended_count': 0,
            'key_players_available': True,
            'available_value': 0,
            'total_value': 0,
            'strength_source': 'national_fallback',
            'strength_tier': entry.get('tier'),
        }

    def _load_club_strength(self) -> Dict[str, Dict[str, Any]]:
        """加载俱乐部强度兜底表（按联赛分组），只读一次并缓存。

        用于球员数据源尚未覆盖的队（典型：低级别升上来的升班马，understat 既无
        本级别本赛季数据、又从未覆盖其低级别历史），避免坍缩到 flat_default(50)。"""
        from storage.frozen_inputs import observed_reads, snapshot_state
        if self._club_strength is not None and not (snapshot_state() or observed_reads() is not None):
            return self._club_strength
        table: Dict[str, Dict[str, Any]] = {}
        path = os.path.join(self.base_dir, 'data', 'club_fallback_strength.json')
        try:
            if exists(path):
                with open(path, 'r', encoding='utf-8') as handle:
                    raw = json.load(handle)
                meta = raw.get('_meta') if isinstance(raw, dict) else None
                if isinstance(meta, dict):
                    for league_code, entries in meta.items():
                        if isinstance(entries, dict):
                            table[league_code] = {
                                k: v for k, v in entries.items()
                                if isinstance(v, dict) and not k.startswith('_')
                            }
        except Exception as exc:
            logger.warning('加载俱乐部强度兜底表失败: %s', exc)
        self._club_strength = table
        return table

    def _club_fallback_strength(self, league_code: str, team_name: str) -> Optional[Dict[str, Any]]:
        """无球员数据时，尝试用俱乐部强度兜底表给出差异化强度。"""
        entry = self._load_club_strength().get(league_code, {}).get(team_name)
        if not isinstance(entry, dict):
            return None
        strength_val = float(entry.get('strength', 50.0))
        attack = float(entry.get('attack', 0.6 + (strength_val - 30.0) / 60.0 * 0.8))
        defense = float(entry.get('defense', attack))
        return {
            'team': team_name,
            'strength': round(strength_val, 2),
            'attack': round(max(0.5, min(1.5, attack)), 4),
            'defense': round(max(0.5, min(1.5, defense)), 4),
            'injured_count': 0,
            'suspended_count': 0,
            'key_players_available': True,
            'available_value': 0,
            'total_value': 0,
            'strength_source': 'club_fallback',
            'strength_tier': entry.get('tier'),
        }

    def get_player_data_path(self, league_code: str, team_name: str) -> str:
        return os.path.join(self.base_dir, league_code, 'players', f'{team_name}.json')

    def _load_league_team_xg(self, league_code: str) -> Optional[Dict[str, Any]]:
        """加载 fetch_understat_team_xg.py 落盘的队级 xG/xGA 表（含逐场 history
        与赛季累计均值），按联赛缓存一次。缺文件返回 None，上层自动回退纯分位。"""
        from storage.frozen_inputs import observed_reads, snapshot_state
        if league_code in self._team_xg and not (snapshot_state() or observed_reads() is not None):
            return self._team_xg[league_code]
        path = os.path.join(self.base_dir, league_code, 'team_xg_understat.json')
        payload: Optional[Dict[str, Any]] = None
        try:
            if exists(path):
                with open(path, 'r', encoding='utf-8') as handle:
                    raw = json.load(handle)
                teams = raw.get('teams') if isinstance(raw, dict) else None
                if isinstance(teams, dict) and teams:
                    league_for = [t.get('season_xg_for_avg') for t in teams.values() if t.get('season_xg_for_avg')]
                    league_against = [t.get('season_xga_avg') for t in teams.values() if t.get('season_xga_avg')]
                    payload = {
                        'teams': teams,
                        'league_xg_for_avg': (sum(league_for) / len(league_for)) if league_for else None,
                        'league_xga_avg': (sum(league_against) / len(league_against)) if league_against else None,
                    }
        except Exception as exc:
            logger.warning('加载队级 xG 表失败 %s: %s', league_code, exc)
        self._team_xg[league_code] = payload
        return payload

    def _team_xg_factors(
        self,
        league_code: str,
        team_name: str,
        cutoff: Optional[str] = None,
    ) -> Optional[Dict[str, float]]:
        """返回 {'attack_factor','defense_factor'}：xG-for / xGA 相对联赛均值的比值。

        cutoff（YYYY-MM-DD）给定时只用该日期之前的场次做 walk-forward 无泄漏均值；
        否则用赛季累计均值（对未来实盘预测合法）。样本不足或缺数据返回 None。"""
        payload = self._load_league_team_xg(league_code)
        if not payload:
            return None
        from storage.frozen_inputs import snapshot_state
        if snapshot_state() is not None and not cutoff:
            return None
        entry = payload['teams'].get(team_name)
        if not isinstance(entry, dict):
            return None
        league_for = payload.get('league_xg_for_avg')
        league_against = payload.get('league_xga_avg')
        if not cutoff and (not league_for or not league_against):
            return None

        if cutoff:
            cutoff = str(cutoff)[:10]
            from domain.xg_data import prior_xg_rows
            def prior_matches(name, team):
                return prior_xg_rows(team.get('matches'), cutoff, team=name)
            league_past = [
                m for name, team in payload['teams'].items() if isinstance(team, dict)
                for m in prior_matches(name, team)
            ]
            if not league_past:
                return None
            league_for = sum(m['xg_for'] for m in league_past) / len(league_past)
            league_against = sum(m['xga'] for m in league_past) / len(league_past)
            if league_for <= 0 or league_against <= 0:
                return None
            past = prior_matches(team_name, entry)
            if len(past) < self.XG_MIN_MATCHES:
                return None
            xg_for = sum(m['xg_for'] for m in past) / len(past)
            xga = sum(m['xga'] for m in past) / len(past)
        else:
            if int(entry.get('n') or 0) < self.XG_MIN_MATCHES:
                return None
            xg_for = entry.get('season_xg_for_avg')
            xga = entry.get('season_xga_avg')
            if xg_for is None or xga is None:
                return None

        attack_factor = max(self.XG_FACTOR_MIN, min(self.XG_FACTOR_MAX, xg_for / league_for))
        # 防守：xGA 越高（被预期失球越多）防守越差，对手 λ 应越高，故 defense 系数
        # 随 xGA 上升而上升（与乘法型 λ 公式 home.attack * away.defense 一致）。
        defense_factor = max(self.XG_FACTOR_MIN, min(self.XG_FACTOR_MAX, xga / league_against))
        return {'attack_factor': attack_factor, 'defense_factor': defense_factor}

    @staticmethod
    def _record_time(raw: Any) -> Optional[datetime]:
        if not isinstance(raw, str) or not raw.strip():
            return None
        try:
            value = datetime.fromisoformat(raw.strip().replace('Z', '+00:00'))
        except ValueError:
            try:
                value = parsedate_to_datetime(raw.strip())
            except (ValueError, TypeError, OverflowError):
                return None
        beijing = timezone(timedelta(hours=8))
        return value.replace(tzinfo=beijing) if value.tzinfo is None else value.astimezone(beijing)

    @classmethod
    def _available_before(cls, record: Dict[str, Any], cutoff: datetime,
                          inherited: bool = False) -> bool:
        """Unknown historical availability is excluded; every supplied clock must be prior."""
        clocks = [record[k] for k in ('available_at', 'captured_at', 'last_updated')
                  if record.get(k)]
        if not clocks:
            return inherited
        parsed = [cls._record_time(raw) for raw in clocks]
        return all(value is not None and value < cutoff for value in parsed)

    def load_player_data(self, league_code: str, team_name: str,
                         reference_date: Optional[str] = None) -> Optional[Dict[str, Any]]:
        cache_params = {'league': league_code, 'team': team_name, 'cutoff': reference_date}
        cached = self.cache.get('load_player_data', cache_params)
        if cached:
            return cached
        file_path = self.get_player_data_path(league_code, team_name)
        if exists(file_path):
            try:
                with open(file_path, 'r', encoding='utf-8') as handle:
                    data = json.load(handle)
                if reference_date:
                    cutoff = self._record_time(reference_date)
                    if cutoff is None or not isinstance(data, dict):
                        return None
                    root_has_clock = any(data.get(k) for k in ('available_at', 'captured_at', 'last_updated'))
                    root_available = self._available_before(data, cutoff)
                    if root_has_clock and not root_available:
                        return None
                    players = [p for p in data.get('players', []) if isinstance(p, dict)
                               and self._available_before(p, cutoff, root_available)]
                    if not players:
                        return None
                    data = {**data, 'players': players}
                self.cache.set('load_player_data', cache_params, data)
                return data
            except Exception as exc:
                logger.warning('加载球员数据失败 %s: %s', team_name, exc)
        return None

    @staticmethod
    def _team_signal_score(team_data: Dict[str, Any]) -> Optional[float]:
        # 当 market_value 缺失时，从已采集的真实信号派生一个队级实力代理分。
        # 英超：FPL 价格 + xG；其余四大联赛：understat 队级 xG/xA + 进球助攻。
        # 任一信号缺失则跳过该项，全部为 0 返回 None（交给上层兜底）。
        players = team_data.get('players', []) if isinstance(team_data, dict) else []
        if not players:
            return None
        fpl_price = 0.0
        xg = 0.0
        xa = 0.0
        goals = 0.0
        assists = 0.0
        for player in players:
            if not isinstance(player, dict):
                continue
            fpl_price += float(player.get('fpl_price_m') or 0.0)
            shooting = player.get('shooting_stats') if isinstance(player.get('shooting_stats'), dict) else {}
            passing = player.get('passing_stats') if isinstance(player.get('passing_stats'), dict) else {}
            technical = player.get('technical_stats') if isinstance(player.get('technical_stats'), dict) else {}
            stats = player.get('stats') if isinstance(player.get('stats'), dict) else {}
            xg += float(shooting.get('xg') or technical.get('expected_goals') or 0.0)
            xa += float(passing.get('xa') or technical.get('expected_assists') or 0.0)
            goals += float(stats.get('goals') or 0.0)
            assists += float(stats.get('assists') or 0.0)
        # 优先用 understat/技术统计的攻击产出（xG 为主），它比 FPL 全队价格之和
        # 更能反映真实强弱（价格之和受阵容人数/人气干扰）；都缺失时退到 FPL 价格。
        output = xg + 0.5 * xa + 0.5 * goals + 0.25 * assists
        if output > 0:
            return output
        return fpl_price if fpl_price > 0 else None

    def _league_signal_ranks(self, league_code: str,
                             reference_date: Optional[str] = None) -> Dict[str, float]:
        # 对一个联赛内所有有信号的队做分位归一（0~1），用于把真实信号映射成强度。
        cache_params = {'league': league_code, 'cutoff': reference_date}
        cached = self.cache.get('league_signal_ranks', cache_params)
        if cached is not None:
            return cached
        scores: Dict[str, float] = {}
        pattern = os.path.join(self.base_dir, league_code, 'players', '*.json')
        for file_path in frozen_glob(pattern):
            team_name = os.path.splitext(os.path.basename(file_path))[0]
            data = self.load_player_data(league_code, team_name, reference_date)
            score = self._team_signal_score(data)
            if score is not None:
                scores[team_name] = score
        ranks: Dict[str, float] = {}
        if len(scores) >= 2:
            ordered = sorted(scores.items(), key=lambda kv: kv[1])
            denom = len(ordered) - 1
            for idx, (team_name, _) in enumerate(ordered):
                ranks[team_name] = idx / denom
        self.cache.set('league_signal_ranks', cache_params, ranks)
        return ranks

    def _historical_goal_factors(self, league_code: str, team_name: str,
                                 reference_date: Optional[str]) -> Optional[Dict[str, Any]]:
        """当季赛前攻防倍率；五场联赛均值先验收缩，不用球员攻击产出代替防守。"""
        cutoff = str(reference_date or datetime.now().date())[:10]
        rows = LeagueOverUnderLearning(self.base_dir)._parse_finished_matches(
            league_code, cutoff, lookback_days=365)
        aliases = load_team_alias_map(self.base_dir)
        canonical = lambda name: normalize_team_name(league_code, name, aliases)
        target = canonical(team_name)
        # 同一赛程别名重复行仅计一次，截止日由共享读取器严格排除。
        fixtures = {}
        for row in rows:
            key = (row['date'], canonical(row['home_team']), canonical(row['away_team']))
            fixtures[key] = row
        rows = list(fixtures.values())
        if not rows:
            return None
        baseline = sum(r['total_goals'] for r in rows) / (2 * len(rows))
        if baseline <= 0:
            return None
        history = []
        for (date, home, away), row in fixtures.items():
            if target == home:
                history.append((date, row['home_goals'], row['away_goals']))
            elif target == away:
                history.append((date, row['away_goals'], row['home_goals']))
        history = sorted(history, reverse=True)[:10]
        if not history:
            return None
        n = len(history)
        prior = float(self.XG_MIN_MATCHES)
        attack = (sum(r[1] for r in history) + prior * baseline) / ((n + prior) * baseline)
        defense = (sum(r[2] for r in history) + prior * baseline) / ((n + prior) * baseline)
        return {
            'attack_factor': max(self.XG_FACTOR_MIN, min(self.XG_FACTOR_MAX, attack)),
            'defense_factor': max(self.XG_FACTOR_MIN, min(self.XG_FACTOR_MAX, defense)),
            'sample_size': n, 'prior_matches': prior,
            'per_team_baseline': baseline,
            'league_sample_size': len(rows),
            'history_cutoff_exclusive': cutoff,
            'latest_history_date': history[0][0],
            'source': 'current_season_goals_shrunk',
        }

    def _historical_prior_strength(self, league_code: str, team_name: str,
                                   reference_date: str) -> Dict[str, Any]:
        """Use prior match goals when no dated player signal can be established."""
        history = self._historical_goal_factors(league_code, team_name, reference_date)
        return {
            'team': team_name, 'strength': 50.0,
            'attack': round(history['attack_factor'], 4) if history else 1.0,
            'defense': round(history['defense_factor'], 4) if history else 1.0,
            'injured_count': 0, 'suspended_count': 0, 'key_players_available': True,
            'available_value': 0, 'total_value': 0,
            'strength_source': 'historical_goals_prior' if history else 'historical_neutral_prior',
            'attack_defense_evidence': history or {
                'source': 'no_available_prior', 'sample_size': 0,
                'history_cutoff_exclusive': str(reference_date)[:10]},
        }

    def _strength_from_signal(self, league_code: str, team_name: str, team_data: Dict[str, Any],
                              reference_date: Optional[str] = None) -> Optional[Dict[str, Any]]:
        # 用联赛内分位把真实信号映射成 strength/attack/defense。
        ranks = self._league_signal_ranks(league_code, reference_date)
        pct = ranks.get(team_name)
        if pct is None:
            return None
        strength = 30.0 + pct * 60.0
        attack = 0.6 + pct * 0.8
        defense = 1.0
        history = self._historical_goal_factors(league_code, team_name, reference_date)
        if history:
            attack = history['attack_factor']
            defense = history['defense_factor']
        return {
            'team': team_name,
            'strength': round(strength, 2),
            'attack': round(attack, 4),
            'defense': round(defense, 4),
            'injured_count': len([
                p for p in team_data.get('players', [])
                if p.get('transfer_status') == 'injured'
                and self._injury_record_fresh(p, reference_date)
            ]),
            'suspended_count': len([
                p for p in team_data.get('players', [])
                if p.get('transfer_status') == 'suspended'
                and self._injury_record_fresh(p, reference_date)
            ]),
            'key_players_available': True,
            'available_value': 0,
            'total_value': 0,
            'strength_source': 'rating_signal',
            'strength_percentile': round(pct, 4),
            'attack_defense_evidence': history or {
                'source': 'attack_signal_neutral_defense', 'sample_size': 0,
                'history_cutoff_exclusive': str(reference_date or datetime.now().date())[:10],
            },
        }

    def _apply_xg_blend(self, result: Dict[str, Any], league_code: str, team_name: str,
                        cutoff: Optional[str] = None,
                        xg_blend_weight_override: Optional[float] = None) -> Dict[str, Any]:
        """把队级真实 xG/xGA 量级凸组合进 attack/defense（per-league 权重隔离）。

        直击原分位映射 attack==defense 拍平、量级被丢弃的问题：attack 由 xG-for、
        defense 由 xGA 各自独立驱动。缺 xG / 样本不足 / 权重为 0 时原样返回。

        cutoff（YYYY-MM-DD）给定时只用该日期之前的 xG 场次做 walk-forward 无泄漏均值
        （回测传当场 date）；None 时用赛季累计均值（对未来实盘预测合法）。"""
        profile_weight = self.profile_resolver.resolve(league_code).get('xg_strength_weight') if self.profile_resolver else None
        weight = (
            float(xg_blend_weight_override)
            if xg_blend_weight_override is not None
            else float(profile_weight)
            if profile_weight is not None
            else self.XG_STRENGTH_WEIGHT_BY_LEAGUE.get(league_code, self.XG_STRENGTH_WEIGHT)
        )
        if not weight or weight <= 0:
            return result
        factors = self._team_xg_factors(league_code, team_name, cutoff=cutoff)
        if not factors:
            return result
        base_attack = float(result.get('attack', 1.0))
        base_defense = float(result.get('defense', 1.0))
        blended_attack = base_attack * (1.0 - weight) + factors['attack_factor'] * weight
        blended_defense = base_defense * (1.0 - weight) + factors['defense_factor'] * weight
        result['attack'] = round(blended_attack, 4)
        result['defense'] = round(blended_defense, 4)
        result['xg_attack_factor'] = round(factors['attack_factor'], 4)
        result['xg_defense_factor'] = round(factors['defense_factor'], 4)
        result['xg_blend_weight'] = weight
        return result

    @staticmethod
    def _player_minutes(player: Dict[str, Any]) -> float:
        """球员出场时间（分钟），作为“重要度”的代理。缺失但有出场则给基线。"""
        stats = player.get('stats') if isinstance(player.get('stats'), dict) else {}
        try:
            minutes = float(stats.get('minutes') or 0.0)
        except (TypeError, ValueError):
            minutes = 0.0
        if minutes > 0:
            return minutes
        try:
            appearances = float(stats.get('appearances') or 0.0)
        except (TypeError, ValueError):
            appearances = 0.0
        # 有出场记录但缺分钟数：给保守基线，避免关键人被当成 0 贡献而漏算。
        return TeamStrengthService.INJURY_MIN_MINUTES_BASELINE if appearances > 0 else 0.0

    def _phase_absence_share(self, players, positions, absent_players) -> float:
        """某位置组内“缺阵出场时间 / 该位置组全员出场时间”的份额（0~1）。

        用出场时间份额衡量缺阵球员对该位置组的重要度：主力（高出场）缺阵份额大，
        边缘/青训（0 出场）几乎不影响。分母含缺阵者本身，天然落在 [0,1]。"""
        pos_set = set(positions)
        total = 0.0
        absent = 0.0
        absent_names = {id(p) for p in absent_players}
        for player in players:
            if not isinstance(player, dict) or player.get('position') not in pos_set:
                continue
            minutes = self._player_minutes(player)
            total += minutes
            if id(player) in absent_names:
                absent += minutes
        if total <= 0:
            return 0.0
        return max(0.0, min(1.0, absent / total))

    def _injury_record_fresh(self, player: Dict[str, Any], reference_date: Optional[str]) -> bool:
        """伤停记录是否新鲜：球员 last_updated 距 reference_date 在阈值天内才采信。

        reference_date 为比赛日（YYYY-MM-DD）；缺失则用今天。球员无 last_updated 时
        无法证伪新鲜度——保守起见按“不新鲜”处理，宁可零回归也不注入无法验证的旧伤。"""
        raw = player.get('last_updated')
        if not raw or not isinstance(raw, str):
            return False
        record_dt = self._record_time(raw)
        if record_dt is None:
            return False
        ref_dt = None
        if reference_date:
            try:
                ref_dt = datetime.fromisoformat(str(reference_date).replace('Z', '+00:00'))
            except (ValueError, TypeError):
                return False
        if ref_dt is None:
            ref_dt = datetime.now(timezone(timedelta(hours=8)))
        beijing = timezone(timedelta(hours=8))
        record_dt = record_dt.replace(tzinfo=beijing) if record_dt.tzinfo is None else record_dt.astimezone(beijing)
        ref_dt = ref_dt.replace(tzinfo=beijing) if ref_dt.tzinfo is None else ref_dt.astimezone(beijing)
        if reference_date and len(str(reference_date)) == 10 and record_dt.date() >= ref_dt.date():
            return False
        age_days = (ref_dt - record_dt).total_seconds() / 86400
        return 0 <= age_days <= self.INJURY_MAX_DATA_AGE_DAYS

    # 繁→简转换器（懒加载）：okooo 名字多为简体，本地 roster 混有繁体（如「萊奧」「盧卡斯」），
    # 不转换会导致同名不匹配。opencc 缺失时降级为原样（不引入硬依赖，最多损失部分匹配率）。
    _T2S_CONVERTER: Any = None
    _T2S_TRIED = False

    @classmethod
    def _to_simplified(cls, text: str) -> str:
        if not text:
            return text
        if not cls._T2S_TRIED:
            cls._T2S_TRIED = True
            try:
                import opencc  # type: ignore
                cls._T2S_CONVERTER = opencc.OpenCC('t2s')
            except Exception:
                cls._T2S_CONVERTER = None
        conv = cls._T2S_CONVERTER
        if conv is None:
            return text
        try:
            return conv.convert(text)
        except Exception:
            return text

    @classmethod
    def _name_variants(cls, name: Any) -> List[str]:
        """把一个人名归一成若干可比形态，供跨语言/跨库宽松匹配。

        - 去掉分隔符（·•・.．’' 空格 - , 逗号）后的紧凑串；
        - 中文统一转简体（吸收繁简差异，如「萊奧」→「莱奥」）；
        - 拉丁「姓, 名」→「名 姓」两序都留；小写化。
        返回去空后的候选列表，全部为紧凑无分隔形态。"""
        raw = str(name or '').strip()
        if not raw:
            return []
        raw = cls._to_simplified(raw)
        seps = "·•・.．’'，,　\t -"
        variants = set()

        def _compact(text: str) -> str:
            out = text
            for ch in seps:
                out = out.replace(ch, '')
            return out.lower().strip()

        base = raw.replace('，', ',')
        # 拉丁「姓, 名」形式：既存原序，也存「名 姓」翻转序。
        if ',' in base:
            parts = [p.strip() for p in base.split(',') if p.strip()]
            if len(parts) >= 2:
                variants.add(_compact(''.join(parts)))
                variants.add(_compact(''.join(reversed(parts))))
                # 仅姓氏（拉丁常用姓氏匹配）
                variants.add(_compact(parts[0]))
        variants.add(_compact(base))
        return [v for v in variants if len(v) >= 2]

    def _match_roster_player(self, okooo_name: str,
                             roster_variants: List[Tuple[Any, set]]) -> Optional[Dict[str, Any]]:
        """把一个 okooo 缺阵名字匹配到本地 roster 球员：任一形态互为子串即命中。

        roster_variants 为预先算好的 [(player, {变体...}), ...]，避免重复归一。
        okooo 中文名常是本地拉丁名的音译，无法直接相等，故用「一方包含另一方」宽松匹配；
        为降误配，子串匹配要求较短一方长度 ≥ 3（两字以内只接受完全相等）。"""
        cand = self._name_variants(okooo_name)
        if not cand:
            return None
        for player, rvars in roster_variants:
            for a in cand:
                for b in rvars:
                    if a == b:
                        return player
                    short, long = (a, b) if len(a) <= len(b) else (b, a)
                    if len(short) >= 3 and short in long:
                        return player
        return None

    def _okooo_absent_players(self, players: List[Dict[str, Any]],
                              okooo_injuries: Any) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """把 okooo「预计伤停」逐球员名单映射到 roster；返回 (已匹配 roster 球员, 未匹配缺阵项)。

        - 只采信状态为 injured/suspended 的项（'疑'/doubtful 不计整场缺阵）；
        - 已匹配的复用 roster 的位置与出场时间做位置感知折减；
        - 未匹配的保留 {name,value_wan,status} 供身价兜底折减，绝不静默丢弃。"""
        matched: List[Dict[str, Any]] = []
        unmatched: List[Dict[str, Any]] = []
        if not isinstance(okooo_injuries, list) or not okooo_injuries:
            return matched, unmatched
        roster_variants = [
            (p, set(self._name_variants(p.get('name'))) | set(self._name_variants(p.get('name_en'))))
            for p in players if isinstance(p, dict)
        ]
        seen_ids = set()
        for item in okooo_injuries:
            if not isinstance(item, dict):
                continue
            if item.get('status') not in self.OKOOO_INJURY_STATUSES:
                continue
            player = self._match_roster_player(str(item.get('name') or ''), roster_variants)
            if player is not None and id(player) not in seen_ids:
                seen_ids.add(id(player))
                matched.append(player)
            elif player is None:
                unmatched.append(item)
        return matched, unmatched

    @staticmethod
    def _phase_value_share(unmatched: List[Dict[str, Any]], reference_value_wan: float) -> float:
        """未匹配缺阵项的身价兜底份额：缺阵身价 / 参考身价（okooo 全队/首发身价），落 [0,1]。

        位置未知，无法归到攻/防位置组，故按身价占比给一个整体折减代理，由调用方同时施加
        到 attack 与 defense（保守、对称）。参考身价用 okooo 的全队/首发身价——因本地 roster
        的 market_value 全项目恒为 0，无法做分母；okooo 阵容页身价是当前唯一可用量纲。
        reference_value_wan<=0 时返回 0（零回归，不臆造折减）。"""
        if reference_value_wan <= 0:
            return 0.0
        loss = sum(float(it.get('value_wan') or 0.0) for it in unmatched if isinstance(it, dict))
        return max(0.0, min(1.0, loss / reference_value_wan))

    def _apply_injury_adjustment(self, result: Dict[str, Any], league_code: str,
                                 team_data: Optional[Dict[str, Any]],
                                 reference_date: Optional[str] = None,
                                 okooo_injuries: Any = None,
                                 okooo_squad_value_wan: Optional[float] = None) -> Dict[str, Any]:
        """按伤停球员的出场时间份额折减 attack/defense（进攻位压 attack、防守位抬 defense）。

        - 进攻位（前锋/中场）缺阵 → attack *= (1 - w*share) ，本队 λ 降；
        - 防守位（后卫/门将）缺阵 → defense *= (1 + w*share)，对手 λ 升（defense 是漏球系数）；
        - share=缺阵出场时间/该位置组总出场时间，主力缺阵份额大、边缘人几乎为 0；
        - 折减单侧封顶 INJURY_MAX_PHASE_PENALTY，防脏数据打崩 λ；

        缺阵来源双通道（okooo 优先）：
        - **okooo 通道**：传入 okooo_injuries（阵容页「预计伤停」逐球员名单）时，以它为**当前**
          缺阵权威源（天然新鲜、全联赛通用、按 MatchID 驱动），豁免 last_updated 新鲜度闸。
          匹配到 roster 的复用位置+出场时间做位置感知折减；匹配不到的高价缺阵按身价份额
          兜底对称折减，绝不静默丢弃。此时**不再叠加** roster transfer_status 通道，避免与旧
          季静态标记双计/污染。
        - **roster 通道（兜底）**：无 okooo 名单时，退回 roster transfer_status=injured/suspended
          且仅采信 reference_date 前 INJURY_MAX_DATA_AGE_DAYS 天内的新鲜记录（治静默旧伤）。
        - 无任何缺阵数据 / 数据全过期（多数无源联赛现状）份额恒 0 → 完全零回归。
        诊断字段写入 result['injury_impact'] 便于报告与复盘取证。"""
        weight = self.INJURY_IMPACT_WEIGHT_BY_LEAGUE.get(league_code, self.INJURY_IMPACT_WEIGHT)
        if not weight or weight <= 0 or not isinstance(team_data, dict):
            return result
        players = team_data.get('players') or []
        if not players:
            return result

        # 缺阵来源判定：优先 okooo 阵容「预计伤停」逐球员名单（当前、全联赛通用）。
        matched, unmatched = self._okooo_absent_players(players, okooo_injuries)
        source = None
        value_share = 0.0
        if matched or unmatched:
            source = 'okooo_lineup'
            absent = matched
            # 未匹配缺阵按身价份额兜底：分母优先用 okooo 全队身价（本地 roster 身价恒 0）。
            ref_value = float(okooo_squad_value_wan or 0.0)
            if ref_value <= 0:
                ref_value = sum(
                    float(p.get('market_value') or 0.0) for p in players if isinstance(p, dict)
                )
            value_share = self._phase_value_share(unmatched, ref_value)
        else:
            # 无 okooo 名单：退回 roster transfer_status + 新鲜度闸（原有零回归行为）。
            absent_all = [
                p for p in players
                if isinstance(p, dict) and p.get('transfer_status') in ('injured', 'suspended')
            ]
            if not absent_all:
                return result
            absent = [p for p in absent_all if self._injury_record_fresh(p, reference_date)]
            if not absent:
                # 有伤停标记但全部过期：明确落“陈旧未采信”诊断态，避免静默当作无伤停。
                result['injury_impact'] = {
                    'weight': round(float(weight), 4),
                    'applied': False,
                    'reason': 'stale_records',
                    'source': 'roster_status',
                    'stale_absent_count': len(absent_all),
                    'max_data_age_days': self.INJURY_MAX_DATA_AGE_DAYS,
                }
                return result
            source = 'roster_status'

        attack_share = self._phase_absence_share(players, self.INJURY_ATTACK_POSITIONS, absent)
        defense_share = self._phase_absence_share(players, self.INJURY_DEFENSE_POSITIONS, absent)
        # okooo 未匹配高价缺阵：位置未知，按身价份额对攻/防对称兜底折减（不静默丢弃）。
        value_component = weight * value_share * self.OKOOO_UNMATCHED_VALUE_WEIGHT
        attack_penalty = min(self.INJURY_MAX_PHASE_PENALTY, weight * attack_share + value_component)
        defense_penalty = min(self.INJURY_MAX_PHASE_PENALTY, weight * defense_share + value_component)
        if attack_penalty <= 0 and defense_penalty <= 0:
            result['injury_impact'] = {
                'applied': False,
                'weight': round(float(weight), 4),
                'source': source,
                'reason': 'zero_share',
                'fresh_absent_count': len(absent),
                'unmatched_count': len(unmatched),
            }
            return result
        base_attack = float(result.get('attack', 1.0))
        base_defense = float(result.get('defense', 1.0))
        adj_attack = max(0.5, base_attack * (1.0 - attack_penalty))
        adj_defense = min(1.5, base_defense * (1.0 + defense_penalty))
        result['attack'] = round(adj_attack, 4)
        result['defense'] = round(adj_defense, 4)
        result['injury_impact'] = {
            'applied': True,
            'weight': round(float(weight), 4),
            'source': source,
            'fresh_absent_count': len(absent),
            'unmatched_count': len(unmatched),
            'unmatched_value_share': round(value_share, 4),
            'attack_absence_share': round(attack_share, 4),
            'defense_absence_share': round(defense_share, 4),
            'attack_penalty': round(attack_penalty, 4),
            'defense_penalty': round(defense_penalty, 4),
            'attack_before': round(base_attack, 4),
            'attack_after': round(adj_attack, 4),
            'defense_before': round(base_defense, 4),
            'defense_after': round(adj_defense, 4),
        }
        return result

    @_observed_strength
    def analyze_team_strength(self, league_code: str, team_name: str,
                              match_date: Optional[str] = None,
                              xg_blend_weight_override: Optional[float] = None,
                              okooo_injuries: Any = None,
                              okooo_squad_value_wan: Optional[float] = None) -> Dict[str, Any]:
        override_weight = None if xg_blend_weight_override is None else float(xg_blend_weight_override)
        # okooo 缺阵名单进 cache key：同队同日不同缺阵名单必须区分，避免命中过期折减。
        # 只取 (name,status) 参与签名，身价波动不改折减档位、不必击穿缓存。
        okooo_key = None
        if isinstance(okooo_injuries, list) and okooo_injuries:
            okooo_key = sorted(
                (str(it.get('name') or ''), str(it.get('status') or ''))
                for it in okooo_injuries if isinstance(it, dict)
            )
        cache_params = {'league': league_code, 'team': team_name, 'cutoff': match_date,
                        'xg_weight_override': override_weight, 'okooo_inj': okooo_key}
        cached = self.cache.get('analyze_team_strength', cache_params)
        if cached:
            return cached
        team_data = self.load_player_data(league_code, team_name, match_date)
        if not team_data:
            result = (self._historical_prior_strength(league_code, team_name, match_date)
                      if match_date else self._club_fallback_strength(league_code, team_name))
            if result is None:
                result = self._national_fallback_strength(team_name)
            if result is None:
                result = {
                    'team': team_name,
                    'strength': 50.0,
                    'attack': 1.0,
                    'defense': 1.0,
                    'injured_count': 0,
                    'suspended_count': 0,
                    'key_players_available': True,
                    'available_value': 0,
                    'total_value': 0,
                    'strength_source': 'flat_default',
                }
        else:
            players = team_data.get('players', [])
            injured_players = [
                player for player in players
                if player.get('transfer_status') == 'injured'
                and self._injury_record_fresh(player, match_date)
            ]
            suspended_players = [
                player for player in players
                if player.get('transfer_status') == 'suspended'
                and self._injury_record_fresh(player, match_date)
            ]
            available_players = [player for player in players if player.get('transfer_status') == 'current']
            total_value = sum(player.get('market_value', 0) for player in players)
            available_value = sum(player.get('market_value', 0) for player in available_players)
            attack_players = [player for player in available_players if player.get('position') in ['前锋', '中场']]
            defense_players = [player for player in available_players if player.get('position') in ['后卫', '门将']]
            attack = 1.0
            if attack_players:
                attack = sum(player.get('market_value', 0) for player in attack_players) / len(attack_players) / 50 + 0.5
                attack = max(0.5, min(1.5, attack))
            defense = 1.0
            if defense_players:
                defense = sum(player.get('market_value', 0) for player in defense_players) / len(defense_players) / 50 + 0.5
                defense = max(0.5, min(1.5, defense))
            base_strength = 50.0
            if total_value > 0:
                value_ratio = available_value / total_value
                base_strength += (value_ratio - 0.5) * 50
            avg_value = total_value / len(players) if players else 0
            value_strength = min(50, avg_value / 2)
            base_strength += value_strength
            strength = max(10, min(95, base_strength))
            key_positions = ['前锋', '中场', '后卫', '门将']
            key_players_available = True
            for position in key_positions:
                position_players = [player for player in available_players if player.get('position') == position]
                if not position_players:
                    key_players_available = False
                    break
            result = {
                'team': team_name,
                'strength': strength,
                'attack': attack,
                'defense': defense,
                'injured_count': len(injured_players),
                'suspended_count': len(suspended_players),
                'key_players_available': key_players_available,
                'available_value': available_value,
                'total_value': total_value,
            }
            # 球员档案存在但无任何市值数据（全项目当前 market_value 恒为 0）。
            # 优先用已采集的真实信号（英超 FPL 价格+xG；其余四大联赛 understat xG/xA+进球助攻）
            # 按联赛内分位派生强度；信号也缺失时退到俱乐部兜底表、再退国家队兜底表、
            # 最后退到 flat_default（由下游 λ 校准用市场盘口锚定，避免坍缩成 0-0）。
            if total_value <= 0:
                signal = self._strength_from_signal(league_code, team_name, team_data, reference_date=match_date)
                if signal is not None:
                    result = signal
                else:
                    club = (self._historical_prior_strength(league_code, team_name, match_date)
                            if match_date else self._club_fallback_strength(league_code, team_name))
                    national = club or self._national_fallback_strength(team_name)
                    if national is not None:
                        result = national
                    else:
                        result['strength_source'] = 'flat_default'
        result = self._apply_xg_blend(
            result,
            league_code,
            team_name,
            cutoff=match_date,
            xg_blend_weight_override=override_weight,
        )
        # 伤停折减放在 xG 融合之后：对最终 attack/defense（含 xG 量级）再按缺阵折减。
        # 优先消费 okooo 阵容「预计伤停」逐球员名单（当前、全联赛通用）；无则退回 roster
        # transfer_status + 新鲜度闸；两者皆空时零回归。
        result = self._apply_injury_adjustment(
            result, league_code, team_data,
            reference_date=match_date, okooo_injuries=okooo_injuries,
            okooo_squad_value_wan=okooo_squad_value_wan,
        )
        self.cache.set('analyze_team_strength', cache_params, result)
        return result
