"""第114轮月初冻结过程权重；原历史预测不重平滑。"""
import copy
import math

import numpy as np
from scripts.research_change_causal_outcome_trend import OutcomeHistory
from scripts.research_change_causal_opponent_changepoint import age_days
from scripts.research_change_causal_shrink_projection import KEEP
from scripts.research_change_mixture_weight_math import fit_weights, verify_weights


class AdaptiveMixtureHistory(OutcomeHistory):
    def __init__(self, raw, native, verify=False):
        super().__init__(raw, verify)
        self.native = {r["id"]: r for r in native}
        self.raw_index = {r["id"]: r for r in raw}
        self.weights = {}
        self.checks.update(independent_month_weight_optima=0,
                           independent_weight_training_matches=0,
                           independent_weight_window_means=0,
                           independent_adaptive_mixture_moments=0,
                           independent_weight_dependency_leaves=0)

    def monthly_weight(self, league, month):
        key = league, month
        if key in self.weights:
            return self.weights[key]
        eligible = [q for q in self.leagues[league]
                    if 1 <= age_days(month, q["date"]) <= 180]
        training = [q for q in eligible if q["id"] in self.original_index]
        excluded = [q["id"] for q in eligible if q["id"] not in self.native]
        assert len(training)+len(excluded) == len(eligible)
        cells, dependency_ids = [], set()
        for q in training:
            parent = self.original_index[q["id"]]
            assert all(q[k] == parent[k] for k in
                       ("id", "date", "league", "home_id", "away_id", "goals"))
            cp = np.array(parent["cp_features"])
            dependency_ids.add(q["id"])
            for side, sign in enumerate((1, -1)):
                vector = cp[22:]+sign*cp[:22]/2
                observed, state_deps = self.observation(q, side)
                trend, mean = vector[:4], vector[:4]-vector[4:8]
                dependency_ids.update(state_deps)
                dependency_ids.update(parent["cp_dependency_ids"][side])
                historical_ids = set(parent["cp_dependency_ids"][side])
                parent_noise = self.noises[tuple(parent["noise_freeze_key"])]
                for window in parent_noise["dependencies"]:
                    historical_ids.update(window["ids"])
                for identity in historical_ids:
                    historical = self.raw_index[identity]
                    dependency_ids.add(identity)
                    dependency_ids.update(self.state(historical)[1])
                if self.verify:
                    team = q[("home_id", "away_id")[side]]
                    gap = 1 if q["season"] == "2026" else 2
                    tail = [p for p in self.leagues[league]
                            if team in (p["home_id"], p["away_id"]) and
                            gap <= age_days(q["date"], p["date"]) <= 365][-24:]
                    assert [p["id"] for p in tail] == parent["cp_dependency_ids"][side]
                    values = [self.observation(p, 0 if p["home_id"] == team else 1)[0]
                              for p in tail]
                    for c in range(4):
                        scalar = sum(float(v[c]) for v in values)/len(values)
                        assert abs(scalar-float(mean[c])) < 1e-12
                        self.checks["independent_weight_window_means"] += 1
                cells.append({"id": q["id"], "side": side,
                              "target": observed.tolist(), "trend": trend.tolist(),
                              "mean": mean.tolist()})
        weights = fit_weights(cells)
        if self.verify:
            independent = [q["id"] for q in sorted(self.raw, key=lambda q: (q["date"], q["id"]))
                           if q["league"] == league and
                           0 < age_days(month, q["date"]) <= 180 and q["id"] in self.native]
            assert independent == [q["id"] for q in training]
            self.checks["independent_month_weight_optima"] += verify_weights(cells, weights)
            self.checks["independent_weight_training_matches"] += len(training)
            for identity in dependency_ids:
                p = self.raw_index[identity]
                assert p["league"] == league and p["date"] < month
                self.checks["independent_weight_dependency_leaves"] += 1
            # Re-enumerate recursive leaves directly from raw dates/team identities.
            independent_leaves = set()
            for q in training:
                parent = self.original_index[q["id"]]
                historical = set().union(*map(set, parent["cp_dependency_ids"]))
                parent_month = q["date"][:7]+"-01"
                teams = {t for p in self.leagues[league] for t in (p["home_id"], p["away_id"])}
                for team in teams:
                    noise_tail = [p for p in self.leagues[league]
                                  if team in (p["home_id"], p["away_id"]) and
                                  2 <= age_days(parent_month, p["date"]) <= 120][-16:]
                    historical.update(p["id"] for p in noise_tail)
                historical.add(q["id"])
                independent_leaves.update(historical)
                for identity in historical:
                    p = self.raw_index[identity]
                    gap = 1 if p["season"] == "2026" else 2
                    independent_leaves.update(a["id"] for a in self.leagues[league]
                                              if gap <= age_days(p["date"], a["date"]) <= 365)
            assert independent_leaves == dependency_ids
        value = {"league": league, "month": month, "weights": weights,
                 "training_ids": [q["id"] for q in training],
                 "cold_start_excluded_ids": excluded,
                 "dependency_ids": sorted(dependency_ids), "cells": cells,
                 "matches": len(training), "correlated_cells": len(cells)}
        self.weights[key] = value
        print("mixture weight frozen", league, month, len(training), weights, flush=True)
        return value

    def build(self, rows):
        # During pollution checks, reconstruct only parents older than the latest
        # requested month plus requested targets; never read later parent outcomes.
        months = {}
        for r in rows:
            months[r["league"]] = max(months.get(r["league"], ""), r["date"][:7]+"-01")
        requested = {r["id"]: r for r in rows}
        required = [requested.get(r["id"], r) for r in self.native.values()
                    if r["id"] in requested or
                    (r["league"] in months and r["date"] < months[r["league"]])]
        required_ids = {r["id"] for r in required}
        required += [r for r in rows if r["id"] not in required_ids]
        original = OutcomeHistory.build(self, required)
        self.original_features = copy.deepcopy(original)
        self.original_index = {r["id"]: r for r in original}
        # Exact fixed controls, retaining their original arithmetic operation order.
        fixed, projected = [], []
        for r in original:
            cp, sides = np.array(r["cp_features"]), []
            for side in (0, 1):
                v = cp[22:]+(1 if side == 0 else -1)*cp[:22]/2
                z = v.copy()
                z[:4] -= v[4:8]/2
                z[4:12] /= 2
                z[12:16] = np.sqrt(v[12:16]**2+v[4:8]**2/4)
                sides.append(z)
            parent = {**r, "cp_features": np.r_[sides[0]-sides[1],
                                                (sides[0]+sides[1])/2].tolist()}
            fixed.append(parent)
            cp = np.array(parent["cp_features"])
            sides = [(cp[22:]+sign*cp[:22]/2)[KEEP] for sign in (1, -1)]
            projected.append({**parent, "cp_features": np.r_[sides[0]-sides[1],
                                                             (sides[0]+sides[1])/2].tolist()})
        self.fixed_features, self.projected_features = fixed, projected
        out = []
        for r in rows:
            parent = self.original_index[r["id"]]
            cp = np.array(parent["cp_features"])
            key = r["league"], r["date"][:7]+"-01"
            weight = np.repeat(self.monthly_weight(*key)["weights"], 2)
            sides = []
            for sign in (1, -1):
                v = cp[22:]+sign*cp[:22]/2
                a, d = v[:4], v[4:8]
                b = a-d
                z = v.copy()
                z[:4] = b+weight*d
                z[12:16] = np.sqrt(v[12:16]**2+weight*(1-weight)*d**2)
                if self.verify:
                    for c in range(4):
                        w, variance = float(weight[c]), float(v[12+c])**2
                        mu = w*float(a[c])+(1-w)*float(b[c])
                        second = w*(variance+float(a[c])**2)+(1-w)*(variance+float(b[c])**2)
                        assert abs(mu-z[c]) < 1e-12
                        assert abs(math.sqrt(second-mu*mu)-z[12+c]) < 1e-12
                        self.checks["independent_adaptive_mixture_moments"] += 1
                    np.testing.assert_array_equal(z[16:], v[16:])
                sides.append(z[KEEP])
            out.append({**requested[r["id"]], "cp_features": np.r_[sides[0]-sides[1],
                (sides[0]+sides[1])/2].tolist(),
                "cp_dependency_ids": parent["cp_dependency_ids"],
                "noise_freeze_key": parent["noise_freeze_key"],
                "mixture_freeze_key": list(key)})
        return out

    def audit(self):
        return {**super().audit(),
                "monthly_mixture_weights": [v for _, v in sorted(self.weights.items())]}
