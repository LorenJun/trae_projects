"""赛前历史压迫/推进与非点球机会的条件关联；不消费胜平负标签。"""
import math

import numpy as np
from scripts.research_change_pressure_territory_history import PressureTerritoryHistory
from scripts.research_change_causal_opponent_changepoint import age_days

POLICY = {
    "schema": "causal_pressure_opportunity_conversion_v1",
    "columns": [0, 1, 2, 3, 4, 5], "reciprocal_columns": [1, 0, 3, 2, 5, 4],
    "encoding": ["log1p_npxg", "log1p_npxga", "already_log1p_ppda",
                 "already_log1p_opponent_ppda", "log1p_deep", "log1p_deep_allowed"],
    "orientation": [1., -1., -1., 1., 1., -1.],
    "prior": [math.log(2.4), math.log(2.4), 2.7, 2.7, math.log(8.), math.log(8.)],
    "league_independent": True, "same_beijing_day_exclusive": True,
    "old_gap_days": 2, "current_gap_days": 1, "window_days": 365,
    "league_half_life_days": 60, "league_prior_games": 6,
    "opponent_games": 8, "opponent_prior_games": 3, "opponent_effect": .5,
    "team_games": 24, "team_prior_games": 3, "recent_games": 3,
    "conversion_ridge": 6., "conversion_prior_sd": .5,
    "conversion_inputs": "four_oriented_pressure_territory_residuals",
    "conversion_targets": "two_oriented_log1p_npxg_residuals_not_match_labels",
    "conversion_center": "three_zero_pseudo_observations",
    "conversion_fit": "team_own_past_only",
    "interpretation": "conditional_association_not_causal_effect_of_pressing",
    "team_features": ["six_level", "six_change", "six_last_innovation",
                      "eight_conversion_coefficients", "two_conditioned_levels",
                      "two_unexplained_recent_changes", "two_residual_standard_deviations"],
    "dimension": 64, "trend_only_dimension": 36,
    "no_label_consumption": True, "no_parameter_selection": True,
    "production_activation": False, "untouched_holdout": False,
    "scope": "previously_inspected_postmatch_research",
}


def conversion_summary(values, verify=False):
    """固定先验的岭回归；QR增广最小二乘独立复核正规方程。"""
    n = len(values)
    assert 1 <= n <= 24 and values.shape == (n, 6)
    level = values.sum(axis=0)/(n+3)
    old = values[:-3]
    previous = old.sum(axis=0)/(len(old)+3)
    recent = values[-3:]
    change = (recent.sum(axis=0)-len(recent)*previous)/(len(recent)+3)
    innovation = values[-1]-values[:-1].sum(axis=0)/(n-1+3)
    x, y = values[:, 2:]-level[2:], values[:, :2]-level[:2]
    gram = x.T@x+3*np.outer(level[2:], level[2:])+6*np.eye(4)
    rhs = x.T@y+3*np.outer(level[2:], level[:2])
    beta = np.linalg.solve(gram, rhs)
    assert np.max(abs(gram@beta-rhs)) < 1e-10
    conditioned = level[:2]+change[2:]@beta
    unexplained = change[:2]-change[2:]@beta
    residual = y-x@beta
    sd = np.sqrt((np.sum(residual**2, axis=0)+3*.5**2)/(n+3))
    result = np.r_[level, change, innovation, beta.ravel(), conditioned, unexplained, sd]
    assert result.shape == (32,) and np.isfinite(result).all()
    error = 0.
    if verify:
        scalar_level = [sum(float(v[j]) for v in values)/(n+3) for j in range(6)]
        scalar_change = [(sum(float(v[j]) for v in recent)-len(recent)*
                          sum(float(v[j]) for v in old)/(len(old)+3))/(len(recent)+3)
                         for j in range(6)]
        scalar_innovation = [float(values[-1, j])-sum(float(v[j]) for v in values[:-1])/
                             (n-1+3) for j in range(6)]
        a = np.array([[float(v[j+2])-scalar_level[j+2] for j in range(4)] for v in values]
                     +[[-math.sqrt(3)*scalar_level[j+2] for j in range(4)]]
                     +[[math.sqrt(6)*float(j == k) for j in range(4)] for k in range(4)])
        b = np.array([[float(v[j])-scalar_level[j] for j in range(2)] for v in values]
                     +[[-math.sqrt(3)*scalar_level[j] for j in range(2)]]+[[0., 0.]]*4)
        independent_beta = np.linalg.lstsq(a, b, rcond=None)[0]
        prediction = [scalar_level[j]+sum(scalar_change[k+2]*independent_beta[k, j]
                                        for k in range(4)) for j in range(2)]
        surplus = [scalar_change[j]-sum(scalar_change[k+2]*independent_beta[k, j]
                                       for k in range(4)) for j in range(2)]
        scalar_sd = [math.sqrt((sum((float(v[j])-scalar_level[j]-sum(
            (float(v[k+2])-scalar_level[k+2])*independent_beta[k, j] for k in range(4)))**2
            for v in values)+3*.5**2)/(n+3)) for j in range(2)]
        expected = np.r_[scalar_level, scalar_change, scalar_innovation,
                         independent_beta.ravel(), prediction, surplus, scalar_sd]
        error = float(np.max(abs(expected-result)))
        np.testing.assert_allclose(expected, result, atol=1e-11, rtol=0)
    return result, error


class PressureConversionHistory(PressureTerritoryHistory):
    def __init__(self, raw, verify=False):
        super().__init__(raw, verify)
        self.checks.update(independent_conversion_qr_fits=0, max_conversion_qr_error=0.)
        for q in raw:
            p = np.array(q["process_statistics"])
            np.testing.assert_array_equal(p[0, :2], p[1, [1, 0]])

    @staticmethod
    def values(q, side):
        p = q["process_statistics"][side]
        return np.array([np.log1p(p[0]), np.log1p(p[1]), p[2], p[3],
                         np.log1p(p[4]), np.log1p(p[5])])

    @staticmethod
    def scalar_values(q, side):
        p = q["process_statistics"][side]
        return [math.log1p(p[0]), math.log1p(p[1]), float(p[2]), float(p[3]),
                math.log1p(p[4]), math.log1p(p[5])]

    def state(self, q):
        key = q["league"], q["date"], q["season"]
        if key not in self.states:
            past = self.eligible(q)
            w = np.array([2**(-age_days(q["date"], p["date"])/60) for p in past])
            base = []
            for side in (0, 1):
                v = np.array([self.values(p, side) for p in past]).reshape(-1, 6)
                base.append((6*np.array(POLICY["prior"])+w@v)/(6+w.sum()))
                if self.verify:
                    scalar = [(6*POLICY["prior"][j]+sum(
                        float(wi)*self.scalar_values(p, side)[j] for wi, p in zip(w, past)))/
                              (6+sum(float(wi) for wi in w)) for j in range(6)]
                    np.testing.assert_allclose(base[-1], scalar, atol=1e-12, rtol=0)
                    self.checks["independent_venue_states"] += 1
            self.states[key] = np.array(base), [p["id"] for p in past]
        return self.states[key]

    def expected(self, q, side):
        base, deps = self.state(q)
        opponent = q[("away_id", "home_id")[side]]
        tail = self.eligible(q, opponent)[-8:]
        swap = POLICY["reciprocal_columns"]
        v = np.array([self.values(p, s)[swap] for p, s in tail]).reshape(-1, 6)
        expected = base[side]+.5*((v.sum(axis=0)+3*base[side])/(len(tail)+3)-base[side])
        if self.verify:
            scalar = [float(base[side, j])+.5*((sum(
                self.scalar_values(p, s)[swap[j]] for p, s in tail)+3*float(base[side, j]))/
                (len(tail)+3)-float(base[side, j])) for j in range(6)]
            np.testing.assert_allclose(expected, scalar, atol=1e-12, rtol=0)
            self.checks["independent_opponent_expectations"] += 1
        return expected, sorted(set(deps+[p["id"] for p, _ in tail]))

    def observation(self, q, side):
        key = q["id"], side
        if key not in self.observations:
            expected, deps = self.expected(q, side)
            residual = (self.values(q, side)-expected)*POLICY["orientation"]
            if self.verify:
                other = [(self.scalar_values(q, side)[j]-float(expected[j]))*
                         POLICY["orientation"][j] for j in range(6)]
                np.testing.assert_allclose(other, residual, atol=1e-12, rtol=0)
                self.checks["independent_residual_coordinates"] += 6
            self.observations[key] = residual, deps
        return self.observations[key]

    def team(self, q, team):
        tail = self.eligible(q, team)[-24:]
        assert tail
        values = np.array([self.observation(p, side)[0] for p, side in tail])
        result, error = conversion_summary(values, self.verify)
        if self.verify:
            self.checks["independent_team_coordinates"] += 32
            self.checks["independent_conversion_qr_fits"] += 1
            self.checks["max_conversion_qr_error"] = max(
                self.checks["max_conversion_qr_error"], error)
        dependencies = {p["id"] for p, _ in tail}
        for p, side in tail:
            dependencies.update(self.observation(p, side)[1])
        return result, [p["id"] for p, _ in tail], sorted(dependencies)

    def build(self, rows):
        out = []
        for q in rows:
            h, hd, hn = self.team(q, q["home_id"])
            a, ad, an = self.team(q, q["away_id"])
            full = np.r_[h-a, (h+a)/2]
            trend = np.r_[h[:18]-a[:18], (h[:18]+a[:18])/2]
            assert full.shape == (64,) and trend.shape == (36,)
            out.append({**q, "cp_features": full.tolist(), "conversion_trend_features": trend.tolist(),
                        "cp_dependency_ids": [hd, ad], "pressure_nested_dependency_ids": [hn, an]})
        return out
