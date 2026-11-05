"""冻结历史对手的压迫与推进创新；只构造赛前特征，不选择模型。"""
from collections import defaultdict
import math

import numpy as np
from scripts.research_change_causal_opponent_changepoint import age_days

POLICY = {
    "schema": "causal_pressure_territory_innovation_v1",
    "columns": [2, 3, 4, 5], "reciprocal_columns": [1, 0, 3, 2],
    "pressure_encoding": "already_log1p_ppda_ratio_no_second_log",
    "territory_encoding": "log1p_deep_counts",
    "orientation": [-1., 1., 1., -1.],
    "prior": [2.7, 2.7, math.log(8.), math.log(8.)],
    "league_independent": True, "same_beijing_day_exclusive": True,
    "old_gap_days": 2, "current_gap_days": 1, "window_days": 365,
    "league_half_life_days": 60, "league_prior_games": 6,
    "opponent_games": 8, "opponent_prior_games": 3, "opponent_effect": .5,
    "team_games": 24, "team_prior_games": 3, "recent_games": 3,
    "team_features": ["shrunk_residual_level", "recent_minus_earlier", "last_innovation"],
    "dimension": 24, "base_dimension": 98, "joint_dimension": 122,
    "no_label_consumption": True, "no_parameter_selection": True,
    "production_activation": False, "untouched_holdout": False,
    "scope": "previously_inspected_postmatch_research",
}


class PressureTerritoryHistory:
    def __init__(self, raw, verify=False):
        self.raw, self.verify = raw, verify
        self.leagues, self.teams = defaultdict(list), defaultdict(list)
        self.states, self.observations = {}, {}
        self.checks = {"raw_reciprocal_coordinates": 0, "independent_venue_states": 0,
                       "independent_opponent_expectations": 0,
                       "independent_residual_coordinates": 0, "independent_team_coordinates": 0}
        for q in sorted(raw, key=lambda r: (r["date"], r["id"])):
            v = np.asarray(q["process_statistics"])
            assert v.shape == (2, 8) and np.isfinite(v).all() and (v >= 0).all()
            np.testing.assert_array_equal(v[0, [2, 3, 4, 5]], v[1, [3, 2, 5, 4]])
            self.checks["raw_reciprocal_coordinates"] += 4
            self.leagues[q["league"]].append(q)
            for side, team in enumerate((q["home_id"], q["away_id"])):
                assert team.isdigit()
                self.teams[q["league"], team].append((q, side))

    @staticmethod
    def values(q, side):
        p = q["process_statistics"][side]
        return np.array([p[2], p[3], np.log1p(p[4]), np.log1p(p[5])])

    @staticmethod
    def scalar_values(q, side):
        p = q["process_statistics"][side]
        return [float(p[2]), float(p[3]), math.log1p(p[4]), math.log1p(p[5])]

    def eligible(self, q, team=None):
        gap = 1 if q["season"] == "2026" else 2
        source = self.leagues[q["league"]] if team is None else self.teams[q["league"], team]
        return [p for p in source
                if gap <= age_days(q["date"], (p if team is None else p[0])["date"]) <= 365]

    def state(self, q):
        key = q["league"], q["date"], q["season"]
        if key not in self.states:
            past = self.eligible(q)
            w = np.array([2**(-age_days(q["date"], p["date"])/60) for p in past])
            base = []
            for side in (0, 1):
                v = np.array([self.values(p, side) for p in past]).reshape(-1, 4)
                base.append((6*np.array(POLICY["prior"])+w@v)/(6+w.sum()))
                if self.verify:
                    scalar = [(6*POLICY["prior"][j]+sum(
                        float(wi)*self.scalar_values(p, side)[j] for wi, p in zip(w, past)))/
                              (6+sum(float(wi) for wi in w)) for j in range(4)]
                    np.testing.assert_allclose(base[-1], scalar, atol=1e-12, rtol=0)
                    self.checks["independent_venue_states"] += 1
            self.states[key] = np.array(base), [p["id"] for p in past]
        return self.states[key]

    def expected(self, q, side):
        base, deps = self.state(q)
        opponent = q[("away_id", "home_id")[side]]
        tail = self.eligible(q, opponent)[-8:]
        # Opponent's reciprocal channels measure what our own channels face.
        v = np.array([self.values(p, s)[[1, 0, 3, 2]] for p, s in tail]).reshape(-1, 4)
        level = (v.sum(axis=0)+3*base[side])/(len(tail)+3)
        expected = base[side]+.5*(level-base[side])
        if self.verify:
            scalar = [float(base[side, j])+.5*((sum(
                self.scalar_values(p, s)[[1, 0, 3, 2][j]] for p, s in tail)+
                3*float(base[side, j]))/(len(tail)+3)-float(base[side, j]))
                      for j in range(4)]
            np.testing.assert_allclose(expected, scalar, atol=1e-12, rtol=0)
            self.checks["independent_opponent_expectations"] += 1
        return expected, sorted(set(deps+[p["id"] for p, _ in tail]))

    def observation(self, q, side):
        key = q["id"], side
        if key not in self.observations:
            expected, deps = self.expected(q, side)
            result = (self.values(q, side)-expected)*POLICY["orientation"]
            if self.verify:
                scalar = [(self.scalar_values(q, side)[j]-float(expected[j]))*
                          POLICY["orientation"][j] for j in range(4)]
                np.testing.assert_allclose(result, scalar, atol=1e-12, rtol=0)
                self.checks["independent_residual_coordinates"] += 4
            self.observations[key] = result, deps
        return self.observations[key]

    def team(self, q, team):
        tail = self.eligible(q, team)[-24:]
        assert tail
        v = np.array([self.observation(p, side)[0] for p, side in tail])
        level = v.sum(axis=0)/(len(v)+3)
        older = v[:-3]
        previous = older.sum(axis=0)/(len(older)+3)
        recent = v[-3:]
        change = (recent.sum(axis=0)-len(recent)*previous)/(len(recent)+3)
        innovation = v[-1]-v[:-1].sum(axis=0)/(len(v)-1+3)
        result = np.r_[level, change, innovation]
        if self.verify:
            scalar = []
            for j in range(4):
                scalar.append(sum(float(x[j]) for x in v)/(len(v)+3))
            for j in range(4):
                prior = sum(float(x[j]) for x in older)/(len(older)+3)
                scalar.append((sum(float(x[j]) for x in recent)-len(recent)*prior)/
                              (len(recent)+3))
            for j in range(4):
                scalar.append(float(v[-1, j])-sum(float(x[j]) for x in v[:-1])/
                              (len(v)-1+3))
            np.testing.assert_allclose(result, scalar, atol=1e-12, rtol=0)
            self.checks["independent_team_coordinates"] += 12
        dependencies = set(p["id"] for p, _ in tail)
        for p, side in tail:
            dependencies.update(self.observation(p, side)[1])
        return result, [p["id"] for p, _ in tail], sorted(dependencies)

    def build(self, rows):
        out = []
        for q in rows:
            h, hd, hn = self.team(q, q["home_id"])
            a, ad, an = self.team(q, q["away_id"])
            cp = np.r_[h-a, (h+a)/2]
            assert len(cp) == 24 and np.isfinite(cp).all()
            out.append({**q, "cp_features": cp.tolist(), "cp_dependency_ids": [hd, ad],
                        "pressure_nested_dependency_ids": [hn, an]})
        return out
