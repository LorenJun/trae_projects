#!/usr/bin/env python3
"""模块说明：定义机器学习预测模型与相关训练或推理辅助逻辑。

机器学习预测模型
基于多模型融合提高预测准确性"""

import os
import json
import math
from datetime import datetime
from typing import Any, Dict, List, Tuple, Optional
import logging

from domain.constants import strength_to_seed_rating

logging.basicConfig(level=logging.INFO)

# ==================== 统计概率模型 ====================

class PoissonModel:
    """泊松分布模型 - 用于大小球分析和比分预测"""

    def __init__(self, league_avg_goals: float = 2.5):
        self.league_avg_goals = league_avg_goals

    def calculate_expected_goals(
        self,
        home_attack: float,
        home_defense: float,
        away_attack: float,
        away_defense: float,
        home_advantage: float = 1.12
    ) -> Tuple[float, float]:
        """
        计算预期进球数
        :return: (主队预期进球, 客队预期进球)
        """
        home_lambda = home_attack * away_defense * self.league_avg_goals * home_advantage
        away_lambda = away_attack * home_defense * self.league_avg_goals
        return (home_lambda, away_lambda)

    def poisson_probability(self, lambda_rate: float, k: int) -> float:
        """计算泊松分布概率 P(X=k)"""
        return (lambda_rate ** k * math.exp(-lambda_rate)) / math.factorial(k)

    def _score_support(self, home_lambda: float, away_lambda: float, minimum: int) -> int:
        """保留完整尾部至每队遗漏质量<1e-12；minimum是支持下限。"""
        rates = (float(home_lambda), float(away_lambda))
        if not all(math.isfinite(r) and 0 <= r <= 12 for r in rates):
            raise ValueError("unsupported goal mean")
        rate = max(rates)
        mass = term = math.exp(-rate)
        k = 0
        while k < minimum or 1.0 - mass > 1e-12:
            k += 1
            term *= rate / k
            mass += term
            if k >= 80:
                break
        return k

    def predict_over_under(
        self,
        home_lambda: float,
        away_lambda: float,
        line: float = 2.5
    ) -> Dict[str, float]:
        """预测大小球"""
        total_lambda = home_lambda + away_lambda
        from domain.actuarial_calibration import totals_distribution
        distribution = totals_distribution(total_lambda, line)
        over = distribution['over']
        under = distribution['under']
        return {
            'over': over['nonpush_stake_share'],
            'under': under['nonpush_stake_share'],
            'over_raw': over['win_stake'],
            'under_raw': under['win_stake'],
            'push': max(0.0, 1.0 - over['win_stake'] - under['win_stake']),
            'total_lambda': total_lambda,
            'line': line,
            'probability_basis': 'nonpush_stake_share',
        }

    def predict_score_probability(
        self,
        home_lambda: float,
        away_lambda: float,
        max_goals: int = 6
    ) -> Dict[str, float]:
        """预测比分概率"""
        score_probs = {}
        max_goals = self._score_support(home_lambda, away_lambda, max_goals)
        for home_goals in range(max_goals + 1):
            for away_goals in range(max_goals + 1):
                home_prob = self.poisson_probability(home_lambda, home_goals)
                away_prob = self.poisson_probability(away_lambda, away_goals)
                score_probs[f"{home_goals}-{away_goals}"] = home_prob * away_prob

        # 计算胜负平概率
        win_prob = sum(
            prob for score, prob in score_probs.items()
            if int(score.split('-')[0]) > int(score.split('-')[1])
        )
        draw_prob = sum(
            prob for score, prob in score_probs.items()
            if int(score.split('-')[0]) == int(score.split('-')[1])
        )
        lose_prob = sum(
            prob for score, prob in score_probs.items()
            if int(score.split('-')[0]) < int(score.split('-')[1])
        )

        # 归一化：网格在 max_goals 处截尾会损失尾部质量，使三者之和 <1，
        # 不归一化会让本模型在加权融合中被系统性低估。
        total = win_prob + draw_prob + lose_prob
        if total > 0:
            score_probs = {s: p / total for s, p in score_probs.items()}
            win_prob /= total
            draw_prob /= total
            lose_prob /= total

        return {
            'score_probs': score_probs,
            'home_win': win_prob,
            'draw': draw_prob,
            'away_win': lose_prob
        }


class DixonColesModel(PoissonModel):
    """Dixon-Coles模型 - 修正的泊松分布，考虑进球相关性"""

    def __init__(self, league_avg_goals: float = 2.5, rho: float = -0.1):
        super().__init__(league_avg_goals)
        self.rho = rho  # 进球相关系数（通常为负值，表示0-0和1-1等低比分关联）

    def dc_probability(
        self,
        home_lambda: float,
        away_lambda: float,
        home_goals: int,
        away_goals: int
    ) -> float:
        """计算Dixon-Coles修正后的概率"""
        # 基础泊松概率
        home_base = self.poisson_probability(home_lambda, home_goals)
        away_base = self.poisson_probability(away_lambda, away_goals)

        # Dixon-Coles 低比分相关性修正（经典 τ 公式）：
        # ρ<0 时应提高 0-0/1-1 平局质量、降低 1-0/0-1，
        # 以修正独立泊松对低比分平局的系统性低估。
        # 整体约束ρ使四格τ均非负；单独裁零会破坏质量守恒与主客均值。
        rho = min(1.0, 1.0 / max(home_lambda * away_lambda, 1e-12),
                  max(self.rho, -1.0 / max(home_lambda, away_lambda, 1e-12)))
        if home_goals == 0 and away_goals == 0:
            rho_adjustment = 1 - home_lambda * away_lambda * rho
        elif home_goals == 1 and away_goals == 1:
            rho_adjustment = 1 - rho
        elif home_goals == 0 and away_goals == 1:
            rho_adjustment = 1 + home_lambda * rho
        elif home_goals == 1 and away_goals == 0:
            rho_adjustment = 1 + away_lambda * rho
        else:
            rho_adjustment = 1

        # 浮点边界保护（四格共同使用同一有效ρ）。
        return home_base * away_base * max(0.0, rho_adjustment)

    def predict_with_dixon_coles(
        self,
        home_lambda: float,
        away_lambda: float,
        max_goals: int = 6
    ) -> Dict[str, float]:
        """使用Dixon-Coles模型预测"""
        score_probs = {}
        max_goals = self._score_support(home_lambda, away_lambda, max_goals)
        for home_goals in range(max_goals + 1):
            for away_goals in range(max_goals + 1):
                prob = self.dc_probability(home_lambda, away_lambda, home_goals, away_goals)
                score_probs[f"{home_goals}-{away_goals}"] = prob

        # 归一化
        total_prob = sum(score_probs.values())
        for score in score_probs:
            score_probs[score] /= total_prob

        # 计算胜负平概率
        win_prob = sum(
            prob for score, prob in score_probs.items()
            if int(score.split('-')[0]) > int(score.split('-')[1])
        )
        draw_prob = sum(
            prob for score, prob in score_probs.items()
            if int(score.split('-')[0]) == int(score.split('-')[1])
        )
        lose_prob = sum(
            prob for score, prob in score_probs.items()
            if int(score.split('-')[0]) < int(score.split('-')[1])
        )

        return {
            'score_probs': score_probs,
            'home_win': win_prob,
            'draw': draw_prob,
            'away_win': lose_prob,
            'model': 'Dixon-Coles'
        }


# ==================== 评级系统模型 ====================

class EloRatingSystem:
    """Elo评级系统"""

    def __init__(self, k_factor: int = 32, home_advantage: int = 100):
        self.k_factor = k_factor
        self.home_advantage = home_advantage
        self.ratings: Dict[str, float] = {}

    def get_rating(self, team: str) -> float:
        """获取球队评级"""
        return self.ratings.get(team, 1500)  # 默认1500

    def set_rating(self, team: str, rating: float):
        """设置球队评级"""
        self.ratings[team] = rating

    def predict_match(self, home_team: str, away_team: str, home_advantage: Optional[float] = None) -> Dict[str, float]:
        """预测比赛（包含可用的平局概率近似）。

        说明：
        - 传统 Elo 二元 logistic 会导致 home_win + away_win = 1，从而 draw 恒为 0。
        - 这会显著拉低平局预测、进而拖累比分/大小球推断。
        - 这里用“实力接近则更易平”的经验项，为 draw 分配合理质量，
          再把剩余概率按 Elo 强弱分配给主/客胜。
        - home_advantage 显式传入时覆盖实例默认（中立场地传 0，消除场地无关的主队加分）。
        """
        ha = self.home_advantage if home_advantage is None else float(home_advantage)
        home_rating = self.get_rating(home_team) + ha
        away_rating = self.get_rating(away_team)

        # Elo 强弱（胜负二元）基准概率
        p_home_raw = 1 / (1 + 10 ** ((away_rating - home_rating) / 400))
        p_home_raw = max(0.001, min(0.999, p_home_raw))
        p_away_raw = 1 - p_home_raw

        # 平局概率：强弱越接近越大（经验近似）
        diff = abs(home_rating - away_rating)
        draw_base = 0.28
        draw_prob = draw_base * math.exp(-diff / 250)
        draw_prob = max(0.08, min(0.32, draw_prob))

        remain = 1 - draw_prob
        home_win_prob = remain * p_home_raw
        away_win_prob = remain * p_away_raw

        return {
            'home_win': home_win_prob,
            'draw': draw_prob,
            'away_win': away_win_prob,
            'home_rating': self.get_rating(home_team),
            'away_rating': self.get_rating(away_team)
        }


class GlickoRatingSystem(EloRatingSystem):
    """Glicko评级系统 - 更精准的评级"""

    def __init__(self, rd_constant: int = 150, vol_constant: float = 0.06):
        super().__init__()
        self.rd_constant = rd_constant  # 评级偏差
        self.vol_constant = vol_constant  # 波动性

    def predict_match(self, home_team: str, away_team: str, home_advantage: Optional[float] = None) -> Dict[str, float]:
        """预测比赛（真正使用 Glicko 的 RD 不确定性收缩）。

        与 Elo 的区别：Glicko 用 g(RD) 因子按评级偏差(RD)对实力差做收缩，
        RD 越大（样本越少/越不确定）预测越向 0.5 回归，从而与 Elo 输出真正区分，
        避免融合中 elo/glicko 双重计入同一信号。
        home_advantage 显式传入时覆盖实例默认（中立场地传 0）。
        """
        ha = self.home_advantage if home_advantage is None else float(home_advantage)
        home_rating = self.get_rating(home_team) + ha
        away_rating = self.get_rating(away_team)

        # Glicko g(RD) 收缩因子：q = ln(10)/400，RD 越大 g 越小、差距被压缩。
        q = math.log(10) / 400.0
        g_rd = 1.0 / math.sqrt(1.0 + 3.0 * (q ** 2) * (self.rd_constant ** 2) / (math.pi ** 2))

        p_home_raw = 1 / (1 + 10 ** (-g_rd * (home_rating - away_rating) / 400))
        p_home_raw = max(0.001, min(0.999, p_home_raw))
        p_away_raw = 1 - p_home_raw

        # 平局概率同样随 RD 升高而抬升（不确定性越大越可能平）
        diff = abs(home_rating - away_rating) * g_rd
        draw_base = 0.28
        draw_prob = draw_base * math.exp(-diff / 250)
        draw_prob = max(0.08, min(0.34, draw_prob))

        remain = 1 - draw_prob
        home_win_prob = remain * p_home_raw
        away_win_prob = remain * p_away_raw

        return {
            'home_win': home_win_prob,
            'draw': draw_prob,
            'away_win': away_win_prob,
            'home_rating': self.get_rating(home_team),
            'away_rating': self.get_rating(away_team),
            'model': 'Glicko'
        }


# ==================== 机器学习模型 ====================

class LogisticRegressionModel:
    """逻辑回归模型"""

    def __init__(self, weights: Dict[str, float] = None):
        # 特征权重
        self.weights = weights or {
            'strength_diff': 0.3,
            'home_advantage': 0.15,
            'form': 0.2,
            'injuries': -0.15,
            'head_to_head': 0.1,
            'motivation': 0.1
        }

    def predict(
        self,
        home_strength: float,
        away_strength: float,
        home_form: float,
        away_form: float,
        home_injuries: int,
        away_injuries: int,
        h2h_home_wins: int,
        h2h_away_wins: int,
        h2h_draws: int,
        home_motivation: float,
        away_motivation: float,
        venue_neutral: bool = False
    ) -> Dict[str, float]:
        """预测比赛结果。

        venue_neutral=True（中立场地）时不计入固定主场项 weights['home_advantage']，
        消除场地无关的主队倾斜。
        """

        # 计算特征
        strength_diff = (home_strength - away_strength) / 100
        form_diff = (home_form - away_form) / 100
        # 主队伤停越多越不利；这里取差值的正向表示，
        # 再乘以负权重 weights['injuries'](<0) 得到正确的负向影响。
        injury_impact = (home_injuries - away_injuries) * 0.02

        total_h2h = h2h_home_wins + h2h_away_wins + h2h_draws
        if total_h2h > 0:
            h2h_advantage = (h2h_home_wins - h2h_away_wins) / total_h2h
        else:
            h2h_advantage = 0

        motivation_diff = (home_motivation - away_motivation) / 100

        # 计算加权和
        home_score = (
            self.weights['strength_diff'] * strength_diff +
            (0.0 if venue_neutral else self.weights['home_advantage']) +
            self.weights['form'] * form_diff +
            self.weights['injuries'] * injury_impact +
            self.weights['head_to_head'] * h2h_advantage +
            self.weights['motivation'] * motivation_diff
        )

        # 转换为概率
        p_home_raw = 1 / (1 + math.exp(-home_score * 5))
        p_home_raw = max(0.001, min(0.999, p_home_raw))
        p_away_raw = 1 - p_home_raw

        # 平局概率经验项：越接近越容易平（避免 draw 恒为0）
        draw_base = 0.30
        draw_prob = draw_base * math.exp(-abs(home_score) * 1.5)
        draw_prob = max(0.08, min(0.34, draw_prob))

        remain = 1 - draw_prob
        home_win_prob = remain * p_home_raw
        away_win_prob = remain * p_away_raw

        return {
            'home_win': home_win_prob,
            'draw': draw_prob,
            'away_win': away_win_prob,
            'model': 'LogisticRegression'
        }


class RandomForestModel:
    """随机森林模型（简化版：连续决策桩）。

    早期实现返回固定概率桶（0.7/0.2/0.1 等），与实力/状态差无连续关系——
    实力差 9 与 11 之间会概率跳变，且只看两维特征。改为对实力差与状态差做
    连续打分，再用 sigmoid + 均势平局先验映射为概率，让输入真正驱动输出。
    """

    def predict_single(
        self,
        home_strength: float,
        away_strength: float,
        home_form: int,
        away_form: int
    ) -> float:
        """主队视角的连续净优势评分（>0 利主，<0 利客）。"""
        strength_term = (home_strength - away_strength) / 20.0
        form_term = (home_form - away_form) / 4.0
        return strength_term + 0.5 * form_term

    def predict(
        self,
        home_strength: float,
        away_strength: float,
        home_form: int,
        away_form: int
    ) -> Dict[str, float]:
        """随机森林预测（连续概率，避免硬编码桶的跳变）。"""
        score = self.predict_single(home_strength, away_strength, home_form, away_form)

        spread = 1.0 / (1.0 + math.exp(-score))  # 0~1，0.5 为均势
        draw_prob = max(0.16, min(0.34, 0.30 - 0.18 * abs(2 * spread - 1.0)))
        remain = 1.0 - draw_prob
        home_win_prob = remain * spread
        away_win_prob = remain * (1.0 - spread)

        return {
            'home_win': home_win_prob,
            'draw': draw_prob,
            'away_win': away_win_prob,
            'model': 'RandomForest'
        }


# ==================== 特殊分析模型 ====================

class XGModel:
    """预期进球(xG)模型"""

    def __init__(self):
        self.home_xg = {}
        self.away_xg = {}

    def calculate_xg(
        self,
        home_shots: int,
        home_shots_on_target: int,
        away_shots: int,
        away_shots_on_target: int,
        home_big_chances: int,
        away_big_chances: int
    ) -> Dict[str, float]:
        """计算xG"""
        # 简化xG计算
        home_xg = home_shots * 0.1 + home_shots_on_target * 0.3 + home_big_chances * 0.4
        away_xg = away_shots * 0.1 + away_shots_on_target * 0.3 + away_big_chances * 0.4

        return {
            'home_xg': home_xg,
            'away_xg': away_xg,
            'total_xg': home_xg + away_xg
        }

    def predict_from_xg(
        self,
        home_xg: float,
        away_xg: float,
        venue_neutral: bool = False
    ) -> Dict[str, float]:
        """基于xG预测。

        venue_neutral=True（中立场地，如世界杯非东道主）时不施加主客场调整，
        两侧用对称系数，避免在中立场制造场地无关的主队倾斜。
        """
        poisson = PoissonModel()

        if venue_neutral:
            home_lambda = home_xg
            away_lambda = away_xg
        else:
            home_lambda = home_xg * 1.1  # 主场调整
            away_lambda = away_xg * 0.9

        score_probs = poisson.predict_score_probability(home_lambda, away_lambda)

        return {
            'home_xg': home_xg,
            'away_xg': away_xg,
            'home_win': score_probs['home_win'],
            'draw': score_probs['draw'],
            'away_win': score_probs['away_win'],
            'model': 'xG'
        }


class BayesianModel:
    """贝叶斯模型"""

    def __init__(self, prior_home_win: float = 0.45, prior_draw: float = 0.27, prior_away_win: float = 0.28):
        # 先验概率（基于联赛历史）
        self.prior_home_win = prior_home_win
        self.prior_draw = prior_draw
        self.prior_away_win = prior_away_win

    def update_with_evidence(
        self,
        home_win: float,
        draw: float,
        away_win: float,
        home_evidence_weight: float = 0.3,
        form_weight: float = 0.2,
        injury_weight: float = 0.15,
        venue_neutral: bool = False
    ) -> Dict[str, float]:
        """根据证据更新概率：posterior = (1-conf)·prior + conf·evidence。

        early 实现的后验只由固定先验×固定权重算出，完全忽略传入的
        home_win/draw/away_win 证据，导致任何对阵都输出同一组常数。
        这里把传入证据归一化为合法分布，再按证据置信度与先验做凸组合，
        让队力等证据真正驱动输出。
        venue_neutral=True（中立场地）时把主/客胜先验与证据权对称化，
        消除“主队先验偏高 + 主队证据权更大”带来的场地无关主队倾斜。
        """

        if venue_neutral:
            sym_prior = (self.prior_home_win + self.prior_away_win) / 2.0
            prior_home_win = sym_prior
            prior_away_win = sym_prior
            sym_weight = (home_evidence_weight + injury_weight) / 2.0
            home_evidence_weight = sym_weight
            injury_weight = sym_weight
        else:
            prior_home_win = self.prior_home_win
            prior_away_win = self.prior_away_win

        prior = (prior_home_win, self.prior_draw, prior_away_win)
        prior_total = sum(prior) or 1.0
        prior = tuple(p / prior_total for p in prior)

        # 传入证据可能含负值（如 draw=1-h/100-a/100 在双方都强时为负），
        # 下限保护后归一化为合法分布，避免无效似然破坏后验。
        eps = 1e-6
        evidence = (max(eps, float(home_win)), max(eps, float(draw)), max(eps, float(away_win)))
        evidence_total = sum(evidence) or 1.0
        evidence = tuple(e / evidence_total for e in evidence)

        # 证据置信度：三个权重的均值，夹紧到 [0,1]，决定证据相对先验的拉动幅度。
        confidence = max(0.0, min(1.0, (home_evidence_weight + form_weight + injury_weight) / 3.0))

        posterior = tuple(
            (1.0 - confidence) * pr + confidence * ev
            for pr, ev in zip(prior, evidence)
        )
        total = sum(posterior) or 1.0
        posterior_home, posterior_draw, posterior_away = (p / total for p in posterior)

        return {
            'home_win': posterior_home,
            'draw': posterior_draw,
            'away_win': posterior_away,
            'model': 'Bayesian'
        }


# ==================== 多模型融合系统 ====================

class MultiModelFusion:
    """多模型融合系统"""

    # 保留旧权重仅供历史调用兼容；正式默认直接使用展开后的基础权重。
    LEGACY_MODEL_WEIGHTS = {
        'poisson': 0.15,
        'dixon_coles': 0.10,
        'elo': 0.15,
        'glicko': 0.10,
        'logistic_regression': 0.12,
        'random_forest': 0.10,
        'xg': 0.10,
        'bayesian': 0.08,
        'expert': 0.05,
        'ensemble': 0.05
    }
    MODEL_WEIGHTS = {
        'poisson': 0.15625,
        'dixon_coles': 0.10625,
        'elo': 0.15625,
        'glicko': 0.10625,
        'logistic_regression': 0.12625,
        'random_forest': 0.10625,
        'xg': 0.10625,
        'bayesian': 0.08625,
        'expert': 0.05,
        'ensemble': 0.0,
    }
    # 用户要求按消融停用；这是显式策略，不是认证训练收益声明。
    LEAGUE_RETIRED_COMPONENTS = {
        'serie_a': ('logistic_regression',),
    }

    @classmethod
    def base_weights_for_league(cls, league_code: str) -> Dict[str, float]:
        weights = cls.MODEL_WEIGHTS.copy()
        for name in cls.LEAGUE_RETIRED_COMPONENTS.get(league_code, ()):
            weights[name] = 0.0
        return cls._normalize_weights(weights)

    # 市场（赔率隐含概率）二次融合默认权重 α（你给的实战默认：常规 0.35）
    DEFAULT_MARKET_ALPHA = 0.35

    def __init__(self, model_weights: Optional[Dict[str, float]] = None):
        self.models = {
            'poisson': PoissonModel(),
            'dixon_coles': DixonColesModel(),
            'elo': EloRatingSystem(),
            'glicko': GlickoRatingSystem(),
            'logistic_regression': LogisticRegressionModel(),
            'random_forest': RandomForestModel(),
            'xg': XGModel(),
            'bayesian': BayesianModel()
        }
        self.model_weights = self._normalize_weights(
            self.MODEL_WEIGHTS.copy() if model_weights is None else model_weights)

    @staticmethod
    def _normalize_weights(weights: Dict[str, float]) -> Dict[str, float]:
        for name, weight in weights.items():
            if name not in MultiModelFusion.MODEL_WEIGHTS:
                raise ValueError(f"Unknown fusion component: {name}")
            if not isinstance(weight, (int, float)) or not math.isfinite(weight) or weight < 0:
                raise ValueError(f"Invalid fusion weight: {name}")
        total_weight = sum(weights.values())
        if total_weight <= 0:
            return dict(weights)
        return {
            model_name: weight / total_weight
            for model_name, weight in weights.items()
        }

    def set_model_weights(self, model_weights: Dict[str, float]):
        """更新模型融合权重。"""
        self.model_weights = self._normalize_weights(model_weights)

    def predict(
        self,
        home_team: str,
        away_team: str,
        home_strength: float,
        away_strength: float,
        home_form: int,
        away_form: int,
        home_injuries: int,
        away_injuries: int,
        h2h_home_wins: int,
        h2h_away_wins: int,
        h2h_draws: int,
        home_motivation: float,
        away_motivation: float,
        home_xg: float,
        away_xg: float,
        home_attack: float,
        home_defense: float,
        away_attack: float,
        away_defense: float,
        market_probs: Optional[Dict[str, float]] = None,
        market_alpha: Optional[float] = None,
        expert_signals: Optional[Dict[str, Any]] = None,
        model_accuracy: Optional[Dict[str, float]] = None,
        historical_ratings: Optional[Dict[str, Dict[str, float]]] = None,
        per_team_baseline: Optional[float] = None,
        home_advantage: Optional[float] = None,
        xg_input_origin: str = "caller_supplied_unverified",
        expected_goals: Optional[Tuple[float, float]] = None,
    ) -> Dict:
        """多模型融合预测

        两阶段融合：
        1) 活跃基础组件的加权融合 -> P_model（停用组件不进入融合）
        2) 与赔率隐含的市场概率做凸组合：final = (1-α)·P_model + α·P_market
        """

        all_predictions = {}

        # 1. 泊松分布模型
        # per_team_baseline 是“单队进球基准”（主链已把整场均值 /2）；
        # 若未传入则回退到旧口径（self.league_avg_goals=2.5 为整场均值）以保持兼容。
        poisson = self.models['poisson']
        dc = self.models['dixon_coles']
        if per_team_baseline is not None and per_team_baseline > 0:
            poisson.league_avg_goals = float(per_team_baseline)
            dc.league_avg_goals = float(per_team_baseline)
        ha = float(home_advantage) if (home_advantage is not None and home_advantage > 0) else 1.12
        # 场地感知中立化：仅当显式传入的主场系数为中立（<=1.0，如世界杯非东道主）时，
        # 把场地无关、硬编码偏主的子模型（elo/glicko/xg/lr/bayesian）中立化。
        # 友谊赛(1.03)/世界杯东道主(1.08)/联赛(1.12) 均不触发，确保联赛与既有行为零回归。
        venue_neutral = home_advantage is not None and float(home_advantage) <= 1.0 + 1e-9
        # 中立场地下评级类模型不加主场分（Elo/Glicko 的 +100 是场地无关倾斜）
        rating_home_adv = 0.0 if venue_neutral else None
        home_lambda, away_lambda = poisson.calculate_expected_goals(
            home_attack, home_defense, away_attack, away_defense,
            home_advantage=ha
        )
        if expected_goals is not None:
            values = tuple(float(v) for v in expected_goals)
            if len(values) != 2 or any(not math.isfinite(v) or v <= 0 for v in values):
                raise ValueError('expected_goals must contain two positive finite prematch lambdas')
            home_lambda, away_lambda = values
        poisson_result = poisson.predict_score_probability(home_lambda, away_lambda)
        all_predictions['poisson'] = poisson_result

        # 2. Dixon-Coles模型
        dc_result = dc.predict_with_dixon_coles(home_lambda, away_lambda)
        all_predictions['dixon_coles'] = dc_result

        # 3. Elo评级模型（优先用持久化的历史评分，无则回退 strength 派生）
        hist = historical_ratings if isinstance(historical_ratings, dict) else {}
        home_hist = hist.get('home') if isinstance(hist.get('home'), dict) else {}
        away_hist = hist.get('away') if isinstance(hist.get('away'), dict) else {}
        elo = self.models['elo']
        elo.set_rating(home_team, float(home_hist.get('elo', strength_to_seed_rating(home_strength))))
        elo.set_rating(away_team, float(away_hist.get('elo', strength_to_seed_rating(away_strength))))
        elo_result = elo.predict_match(home_team, away_team, home_advantage=rating_home_adv)
        all_predictions['elo'] = elo_result

        # 4. Glicko评级模型
        glicko = self.models['glicko']
        glicko.set_rating(home_team, float(home_hist.get('glicko', strength_to_seed_rating(home_strength))))
        glicko.set_rating(away_team, float(away_hist.get('glicko', strength_to_seed_rating(away_strength))))
        glicko_result = glicko.predict_match(home_team, away_team, home_advantage=rating_home_adv)
        all_predictions['glicko'] = glicko_result

        # 5. 逻辑回归模型
        if self.model_weights.get('logistic_regression', 0) > 0:
            lr = self.models['logistic_regression']
            lr_result = lr.predict(
                home_strength, away_strength,
                home_form, away_form,
                home_injuries, away_injuries,
                h2h_home_wins, h2h_away_wins, h2h_draws,
                home_motivation, away_motivation,
                venue_neutral=venue_neutral
            )
            all_predictions['logistic_regression'] = lr_result

        # 6. 随机森林模型
        rf = self.models['random_forest']
        rf_result = rf.predict(home_strength, away_strength, home_form, away_form)
        all_predictions['random_forest'] = rf_result

        # 7. xG模型
        xg = self.models['xg']
        xg_result = xg.predict_from_xg(home_xg, away_xg, venue_neutral=venue_neutral)
        all_predictions['xg'] = xg_result

        # 8. 贝叶斯模型
        if self.model_weights.get('bayesian', 0) > 0:
            bayesian = self.models['bayesian']
            bayesian_result = bayesian.update_with_evidence(
                poisson_result['home_win'],
                poisson_result['draw'],
                poisson_result['away_win'],
                venue_neutral=venue_neutral
            )
            bayesian_result['evidence_origin'] = 'shared_poisson_distribution'
            all_predictions['bayesian'] = bayesian_result

        # 9. 专家系统（接入真实情报信号）
        expert_result = self._expert_system(
            home_strength, away_strength,
            home_form, away_form,
            home_injuries, away_injuries,
            expert_signals=expert_signals,
        )
        all_predictions['expert'] = expert_result

        all_predictions = {
            name: prediction for name, prediction in all_predictions.items()
            if self.model_weights.get(name, 0) > 0
        }
        # 默认已取消 ensemble；只对显式旧版权重调用提供兼容。
        if self.model_weights.get('ensemble', 0) > 0:
            all_predictions['ensemble'] = self._ensemble_predict(
                all_predictions, model_accuracy=model_accuracy)

        # 展开嵌套平均的权重，避免把同一预测再当作独立模型证据。
        model_prediction = self._weighted_fusion(all_predictions)
        effective_weights = self._effective_weights(all_predictions)
        from domain.fusion_learning import FAMILIES as families
        component_audit = {
            "effective_weights": effective_weights,
            "ensemble_independent": False,
            "ensemble_algorithm": "historical_weighted_average",
            "ensemble_retired_from_default": True,
            "active_components": sorted(effective_weights),
            "disabled_components": sorted(name for name in self.MODEL_WEIGHTS
                                          if name not in effective_weights),
            "xg_input_origin": xg_input_origin,
            "goal_input_origin": "premarket_recent_lambda" if expected_goals else "team_attack_defense",
            "random_forest_algorithm": "handwritten_sigmoid_score",
            "logistic_regression_fit": "fixed_coefficients",
            "bayesian_evidence_origin": "shared_poisson_distribution",
            "draw_capped_directional_components": [
                name for name in ("elo", "glicko", "logistic_regression", "random_forest", "expert")
                if name in effective_weights
            ],
            "rating_input_origin": "persistent_ratings" if home_hist and away_hist else "strength_seed",
            "family_weights": {family: sum(effective_weights.get(name, 0) for name in names)
                               for family, names in families.items()},
            "warning": "Components share inputs; family counts are not independent evidence counts.",
        }

        # 第二阶段：与市场（赔率隐含）概率做凸组合 final = (1-α)·P_model + α·P_market
        final_prediction, market_fusion_diag = self._fuse_with_market(
            model_prediction, market_probs, market_alpha
        )

        return {
            'final': final_prediction,
            'model_only': model_prediction,
            'all_models': all_predictions,
            'component_audit': component_audit,
            'market_fusion': market_fusion_diag,
            'home_lambda': home_lambda,
            'away_lambda': away_lambda,
        }

    def _fuse_with_market(
        self,
        model_prediction: Dict[str, float],
        market_probs: Optional[Dict[str, float]],
        market_alpha: Optional[float],
    ) -> Tuple[Dict[str, float], Dict[str, Any]]:
        """市场二次融合：final = (1-α)·P_model + α·P_market。

        无可用市场概率（无真实赔率）时 α 自动置 0，等价于只用模型概率。
        """
        diag: Dict[str, Any] = {'applied': False, 'alpha': 0.0, 'reason': 'no_market_probs'}
        if not isinstance(market_probs, dict):
            return model_prediction, diag

        try:
            mh = float(market_probs.get('home_win'))
            md = float(market_probs.get('draw'))
            ma = float(market_probs.get('away_win'))
        except (TypeError, ValueError):
            return model_prediction, diag

        total = mh + md + ma
        if not all(math.isfinite(p) for p in (mh, md, ma)) or total <= 0 or min(mh, md, ma) < 0:
            diag['reason'] = 'invalid_market_probs'
            return model_prediction, diag
        mh, md, ma = mh / total, md / total, ma / total

        alpha = self.DEFAULT_MARKET_ALPHA if market_alpha is None else float(market_alpha)
        if not math.isfinite(alpha):
            diag['reason'] = 'invalid_market_alpha'
            return model_prediction, diag
        alpha = max(0.0, min(1.0, alpha))

        # 归一化模型概率，保证两侧均为合法分布、融合结果和为 1
        mp_total = (
            float(model_prediction.get('home_win', 0.0))
            + float(model_prediction.get('draw', 0.0))
            + float(model_prediction.get('away_win', 0.0))
        )
        if mp_total > 0:
            norm_model = {
                'home_win': float(model_prediction['home_win']) / mp_total,
                'draw': float(model_prediction['draw']) / mp_total,
                'away_win': float(model_prediction['away_win']) / mp_total,
            }
        else:
            norm_model = {'home_win': 1 / 3, 'draw': 1 / 3, 'away_win': 1 / 3}

        if alpha <= 0.0:
            diag.update({'reason': 'alpha_zero', 'alpha': 0.0,
                         'market_probs': {'home_win': round(mh, 6), 'draw': round(md, 6), 'away_win': round(ma, 6)}})
            # 返回归一化后的模型分布（model_prediction 因网格截尾可能和<1）
            return norm_model, diag

        fused = {
            'home_win': (1 - alpha) * norm_model['home_win'] + alpha * mh,
            'draw': (1 - alpha) * norm_model['draw'] + alpha * md,
            'away_win': (1 - alpha) * norm_model['away_win'] + alpha * ma,
        }
        diag = {
            'applied': True,
            'alpha': round(alpha, 4),
            'reason': 'market_fused',
            'model_probs': {k: round(float(v), 6) for k, v in norm_model.items()},
            'market_probs': {'home_win': round(mh, 6), 'draw': round(md, 6), 'away_win': round(ma, 6)},
        }
        return fused, diag

    def _expert_system(
        self,
        home_strength: float,
        away_strength: float,
        home_form: int,
        away_form: int,
        home_injuries: int,
        away_injuries: int,
        expert_signals: Optional[Dict[str, Any]] = None
    ) -> Dict[str, float]:
        """专家系统：接入真实情报信号（伤停/停赛、核心可用、战意、爆冷、盘口异常）。

        产出连续评分而非固定概率桶，再用 sigmoid + 平局先验映射为概率，
        让 expert 模型携带真实信息量而非硬编码规则。
        """
        signals = expert_signals if isinstance(expert_signals, dict) else {}

        def _num(key: str, default: float = 0.0) -> float:
            try:
                value = signals.get(key)
                return default if value is None else float(value)
            except (TypeError, ValueError):
                return default

        # 主队视角的净优势评分（>0 利主，<0 利客）
        score = 0.0
        factors: List[str] = []

        # 1) 实力差
        strength_gap = home_strength - away_strength
        score += max(-0.30, min(0.30, strength_gap / 50.0))
        if abs(strength_gap) >= 10:
            factors.append(f"实力差{strength_gap:+.0f}")

        # 2) 近况状态差
        form_gap = home_form - away_form
        score += max(-0.15, min(0.15, form_gap * 0.04))
        if abs(form_gap) >= 2:
            factors.append(f"状态差{form_gap:+d}")

        # 3) 伤停 / 停赛（人数差，主队多伤停利客）
        home_out = home_injuries + int(_num('home_suspensions'))
        away_out = away_injuries + int(_num('away_suspensions'))
        out_gap = away_out - home_out
        score += max(-0.18, min(0.18, out_gap * 0.05))
        if out_gap != 0:
            factors.append(f"伤停净差{out_gap:+d}")

        # 4) 核心球员可用性（缺失利对方）
        if 'home_key_available' in signals and not bool(signals.get('home_key_available')):
            score -= 0.10
            factors.append("主队核心缺阵")
        if 'away_key_available' in signals and not bool(signals.get('away_key_available')):
            score += 0.10
            factors.append("客队核心缺阵")

        # 5) 战意 / 动机差
        motivation_gap = _num('home_motivation') - _num('away_motivation')
        score += max(-0.12, min(0.12, motivation_gap / 100.0))
        if abs(motivation_gap) >= 10:
            factors.append(f"战意差{motivation_gap:+.0f}")

        # 6) 情报净倾向（match_intelligence 已折算的主队净利好评分，-1~1）
        intel_bias = max(-1.0, min(1.0, _num('intel_home_bias')))
        if intel_bias:
            score += intel_bias * 0.10
            factors.append(f"情报倾向{intel_bias:+.2f}")

        # 7) 盘口指向的热门方向（市场强烈看好某方时给予小幅确认）
        favorite = str(signals.get('market_favorite') or '').strip().lower()
        fav_strength = max(0.0, min(1.0, _num('market_favorite_strength')))
        if favorite == 'home':
            score += 0.10 * fav_strength
        elif favorite == 'away':
            score -= 0.10 * fav_strength

        # 8) 爆冷风险（高爆冷指数压缩主队方向优势）
        upset_index = max(0.0, min(1.0, _num('upset_index')))
        if upset_index:
            score *= (1.0 - 0.35 * upset_index)
            if upset_index >= 0.4:
                factors.append(f"爆冷指数{upset_index:.2f}")

        # 评分 -> 概率：主客胜由 sigmoid 决定，平局概率随对阵均势上升
        spread = 1.0 / (1.0 + math.exp(-3.2 * score))  # 0~1，0.5 为均势
        draw_base = 0.30 - 0.18 * abs(2 * spread - 1.0)  # 越均势平局越高
        draw = max(0.16, min(0.34, draw_base))
        remaining = 1.0 - draw
        home_win = remaining * spread
        away_win = remaining * (1.0 - spread)

        return {
            'home_win': round(home_win, 6),
            'draw': round(draw, 6),
            'away_win': round(away_win, 6),
            'model': 'Expert',
            'expert_score': round(score, 4),
            'expert_factors': factors,
        }

    def _ensemble_predict(
        self,
        all_predictions: Dict[str, Dict[str, float]],
        model_accuracy: Optional[Dict[str, float]] = None,
        weight_overrides: Optional[Dict[str, float]] = None,
    ) -> Dict[str, float]:
        """兼容历史加权平均；没有训练 meta learner，不称为独立 stacking。

        排除自身/expert/market 避免重复计数；无历史准确率时退化为等权平均。
        """
        accuracy = model_accuracy if isinstance(model_accuracy, dict) else {}
        excluded = {'ensemble', 'expert', 'market'}

        ensemble_home = 0.0
        ensemble_draw = 0.0
        ensemble_away = 0.0
        weight_sum = 0.0
        used_accuracy = False
        component_weights = {}

        for model_name, prediction in all_predictions.items():
            if model_name in excluded or model_name not in self.MODEL_WEIGHTS:
                continue
            acc = accuracy.get(model_name)
            if isinstance(acc, (int, float)) and math.isfinite(acc) and 0 < acc <= 1:
                weight = 0.5 + float(acc) * 1.5  # 与 DynamicWeightAdjuster 一致的口径
                used_accuracy = True
            else:
                weight = 1.0
            if isinstance(weight_overrides, dict) and model_name in weight_overrides:
                weight *= max(0.0, float(weight_overrides.get(model_name) or 0.0))
            ensemble_home += float(prediction['home_win']) * weight
            ensemble_draw += float(prediction['draw']) * weight
            ensemble_away += float(prediction['away_win']) * weight
            weight_sum += weight
            component_weights[model_name] = weight

        if weight_sum <= 0:
            return {'home_win': 1 / 3, 'draw': 1 / 3, 'away_win': 1 / 3, 'model': 'Ensemble'}

        return {
            'home_win': ensemble_home / weight_sum,
            'draw': ensemble_draw / weight_sum,
            'away_win': ensemble_away / weight_sum,
            'model': 'Ensemble',
            'stacking_weighted': used_accuracy,
            'algorithm': 'historical_weighted_average',
            'component_weights': {name: weight / weight_sum for name, weight in component_weights.items()},
        }

    def _effective_weights(
        self, all_predictions: Dict[str, Dict[str, float]],
        weight_overrides: Optional[Dict[str, float]] = None,
    ) -> Dict[str, float]:
        """Flatten known ensemble constituents into base weights; exclusions stay zero."""
        weights = {}
        for name in all_predictions:
            weight = self.model_weights.get(name, 0.0)
            if isinstance(weight_overrides, dict) and name in weight_overrides:
                multiplier = float(weight_overrides[name])
                if not math.isfinite(multiplier) or multiplier < 0:
                    raise ValueError(f"Invalid fusion override: {name}")
                weight *= multiplier
            weights[name] = weight
        ensemble = all_predictions.get("ensemble") or {}
        constituents = ensemble.get("component_weights")
        if isinstance(constituents, dict) and constituents:
            valid = {name: float(value) for name, value in constituents.items()
                     if name in all_predictions and name in self.MODEL_WEIGHTS
                     and name not in {"ensemble", "expert"} and float(value) > 0
                     and weights.get(name, 0) > 0}
            if valid and all(math.isfinite(value) for value in valid.values()):
                mass = weights.pop("ensemble", 0.0)
                total = sum(valid.values())
                for name, value in valid.items():
                    weights[name] += mass * value / total
        total = sum(weights.values())
        return {name: value / total for name, value in weights.items() if value > 0} if total > 0 else {}

    def _weighted_fusion(
        self,
        all_predictions: Dict[str, Dict[str, float]],
        weight_overrides: Optional[Dict[str, float]] = None,
    ) -> Dict[str, float]:
        """加权融合"""
        weights = self._effective_weights(all_predictions, weight_overrides)
        keys = ('home_win', 'draw', 'away_win')
        valid = {}
        for name, weight in weights.items():
            values = [float(all_predictions[name][key]) for key in keys]
            if all(math.isfinite(value) and value >= 0 for value in values) and sum(values) > 0:
                valid[name] = [value / sum(values) for value in values]
        total = sum(weights[name] for name in valid)
        if total <= 0:
            return dict.fromkeys(keys, 1 / 3)
        return {key: sum(weights[name] * values[i] for name, values in valid.items()) / total
                for i, key in enumerate(keys)}


def main():
    """测试多模型融合预测"""
    fusion = MultiModelFusion()

    # 测试比赛：切尔西 vs 曼联
    result = fusion.predict(
        home_team='切尔西',
        away_team='曼联',
        home_strength=65,  # 假设实力值 0-100
        away_strength=70,
        home_form=3,  # 最近5场胜场数
        away_form=4,
        home_injuries=2,
        away_injuries=3,
        h2h_home_wins=2,
        h2h_away_wins=3,
        h2h_draws=1,
        home_motivation=80,
        away_motivation=85,
        home_xg=1.5,
        away_xg=1.8,
        home_attack=1.2,
        home_defense=0.9,
        away_attack=1.4,
        away_defense=0.8
    )

    print("=" * 60)
    print("多模型融合预测结果")
    print("=" * 60)

    final = result['final']
    print(f"\n最终预测:")
    print(f"  主胜概率: {final['home_win']:.1%}")
    print(f"  平局概率: {final['draw']:.1%}")
    print(f"  客胜概率: {final['away_win']:.1%}")

    print(f"\n预期进球:")
    print(f"  主队: {result['home_lambda']:.2f}")
    print(f"  客队: {result['away_lambda']:.2f}")

    print("\n各模型预测详情:")
    for model_name, prediction in result['all_models'].items():
        print(f"  {model_name}: 主胜{prediction['home_win']:.1%}, 平局{prediction['draw']:.1%}, 客胜{prediction['away_win']:.1%}")


if __name__ == "__main__":
    main()
