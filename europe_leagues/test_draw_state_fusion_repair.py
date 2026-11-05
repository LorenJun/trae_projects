"""Verify real arbitration constraints and isolated lean model learning."""

from copy import deepcopy
from datetime import date, timedelta
import math
import unittest

from domain.adjustment_ledger import AdjustmentLedger, OUTCOME_KEYS
from domain.draw_validation_state import capture, restore
from domain.draw_joint_model import projected, prior_validation, ranked_candidate
from domain.draw_classifier import fit, predict
from domain.fusion_learning import family_records, fit_family_weights, mixture
from domain.prospective_validation import fingerprint


class TestDrawStateFusionRepair(unittest.TestCase):
    def row(self, ledger=None, **kwargs):
        ledger = ledger or AdjustmentLedger(dict(zip(OUTCOME_KEYS, [.45,.3,.25])))
        baseline = [ledger.current[k] for k in OUTCOME_KEYS]
        row = {"id":"m1", "league":"la_liga", "date":"2026-10-01", "baseline":baseline}
        row["validation_state"] = capture(
            ledger, league=row["league"], match_id=row["id"], match_date=row["date"],
            baseline=baseline, **kwargs)
        row["execution_state_sha256"] = row["validation_state"]["sha256"]
        return row

    def rehash(self, row):
        state = row["validation_state"]
        state["sha256"] = fingerprint({k:v for k,v in state.items() if k != "sha256"})

    def test_restore_preserves_spent_budget_source_and_flip_lock(self):
        ledger = AdjustmentLedger(dict(zip(OUTCOME_KEYS,[.42,.3,.28])),migration_budget=.11)
        ledger.apply(stage="first",candidate=dict(zip(OUTCOME_KEYS,[.35,.39,.26])),
                     source_group="first")
        restored, _ = restore(self.row(ledger))
        self.assertEqual(restored.snapshot(),ledger.snapshot())
        _, entry = restored.apply(stage="again",candidate=dict(zip(OUTCOME_KEYS,[.34,.4,.26])),
                                  source_group="first")
        self.assertEqual(entry["reason"],"duplicate_source")
        _, entry = restored.apply(stage="other",candidate=dict(zip(OUTCOME_KEYS,[.44,.3,.26])),
                                  source_group="other")
        self.assertEqual(entry["reason"],"second_flip_blocked")

    def test_restore_preserves_decision_only_arbitration(self):
        ledger = AdjustmentLedger(dict(zip(OUTCOME_KEYS,[.4,.35,.25])))
        ledger.arbitrate_decision(stage="decision",candidate_top="draw",source_group="decision")
        restored, _ = restore(self.row(ledger))
        self.assertEqual(restored.decision_top,"draw")
        self.assertEqual(restored.snapshot(),ledger.snapshot())

    def test_budget_projection_cannot_bypass_second_flip_lock(self):
        ledger = AdjustmentLedger(dict(zip(OUTCOME_KEYS,[.3,.25,.45])),migration_budget=.125)
        ledger.apply(stage="first",candidate=dict(zip(OUTCOME_KEYS,[.23,.45,.32])),
                     source_group="first")
        self.assertEqual(ledger._top(ledger.current),"draw")
        before = dict(ledger.current)
        _, entry = ledger.apply(stage="second",candidate=dict(zip(OUTCOME_KEYS,[.2,.43,.37])),
                                source_group="second")
        self.assertEqual(entry["reason"],"budget_projected_second_flip_blocked")
        self.assertFalse(entry["accepted"])
        self.assertEqual(ledger.current,before)
        AdjustmentLedger.from_snapshot(ledger.snapshot())

    def test_invalid_snapshot_budget_mass_and_entry_chain_rejected(self):
        row = self.row()
        for field, value in (("migration_budget",float("nan")),("migration_used",.2),
                             ("final",dict(zip(OUTCOME_KEYS,[.5,.5,.5])))):
            changed = deepcopy(row["validation_state"]["ledger"])
            changed[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                AdjustmentLedger.from_snapshot(changed)
        ledger = AdjustmentLedger(dict(zip(OUTCOME_KEYS,[.45,.3,.25])))
        ledger.apply(stage="one",candidate=dict(zip(OUTCOME_KEYS,[.44,.31,.25])),source_group="one")
        changed=ledger.snapshot()
        changed["entries"][0]["before"] = dict(zip(OUTCOME_KEYS,[.4,.35,.25]))
        with self.assertRaisesRegex(ValueError,"broken_ledger_entry_chain"):
            AdjustmentLedger.from_snapshot(changed)

    def test_state_hash_identity_and_baseline_are_checked(self):
        row=self.row()
        changed=deepcopy(row)
        changed["validation_state"]["experience_gate_locked"]=True
        with self.assertRaisesRegex(ValueError,"integrity"):
            restore(changed)
        for field,value in (("id","wrong"),("league","ligue_1"),("date","2026-10-02"),
                            ("baseline",[.4,.35,.25])):
            changed=deepcopy(row)
            changed[field]=value
            with self.subTest(field=field), self.assertRaises(ValueError):
                restore(changed)

    def test_external_identity_cannot_be_confused_with_internal_id(self):
        row=self.row(identity_key="external_id")
        row["external_id"]="m1"
        row["id"]="internal"
        restore(row)
        row["external_id"]="other"
        with self.assertRaisesRegex(ValueError,"identity_mismatch"):
            restore(row)

    def test_certified_state_requires_execution_payload_binding(self):
        row=self.row()
        row.pop("execution_state_sha256")
        with self.assertRaisesRegex(ValueError,"not_execution_bound"):
            restore(row)
        row["execution_state_sha256"]="wrong"
        with self.assertRaisesRegex(ValueError,"not_execution_bound"):
            restore(row)
        with self.assertRaisesRegex(ValueError,"invalid_draw_evidence_mode"):
            restore(row,evidence_mode="unknown")

    def test_reconstruction_is_never_certified_by_research_success(self):
        row=self.row(source="dated_reconstruction")
        with self.assertRaisesRegex(ValueError,"not_certified"):
            restore(row)
        restore(row,evidence_mode="research")
        with self.assertRaisesRegex(ValueError,"missing_draw_validation_state"):
            restore({k:v for k,v in row.items() if k!="validation_state"})

    def test_projection_obeys_upstream_budget_instead_of_clean_budget(self):
        ledger=AdjustmentLedger(dict(zip(OUTCOME_KEYS,[.5,.3,.2])))
        ledger.apply(stage="prior",candidate=dict(zip(OUTCOME_KEYS,[.45,.35,.2])),source_group="prior")
        row=self.row(ledger)
        proposed=[.35,.45,.2]
        diag={"adjustment_eligible":True,"allow_flip":True}
        actual=projected(row["baseline"],proposed,diag,validation_row=row)
        clean=projected(row["baseline"],proposed,diag)
        self.assertGreater(clean[1],actual[1])
        self.assertLessEqual(actual[1],.4+1e-12)

    def test_projection_honors_experience_lock_and_flip_permission(self):
        diag={"adjustment_eligible":True,"allow_flip":True}
        for kwargs in ({"locked":True},{"flip_permission":False}):
            row=self.row(**kwargs)
            self.assertEqual(projected(row["baseline"],[.3,.5,.2],diag,validation_row=row),
                             row["baseline"])

    def training(self):
        rows=[]
        for i in range(60):
            day=(date(2026,7,1)+timedelta(days=i//2)).isoformat()
            rows.append({"id":str(i),"league":"la_liga","date":day,"y":i%3,
                "market":[.4,.3,.3],"baseline":[.4,.3,.3],
                "features":{"market_draw_logit":math.log(.3/.7),"low_balanced":float(i%2),
                            "favorite_water_change":.1*(i%3),"paired_draw_change":.01*(i%2),
                            "goal_gap":.1,"xg_gap":None},
                "history_audit":{"availability":{"goal":True,"xg":True}}})
        return rows

    def test_missing_states_cannot_create_joint_deployment_evidence(self):
        gate, evaluated=prior_validation(self.training(),league="la_liga",cutoff="2026-08-01")
        self.assertFalse(gate["deployment_authorized"])
        self.assertFalse(evaluated)
        self.assertGreater(gate["excluded_states"]["missing_draw_validation_state"],0)

    def test_residual_model_uses_fixed_market_offset_without_learning_it(self):
        rows=self.training()
        p,diag=ranked_candidate(rows,league="la_liga",cutoff="2026-08-01",
                                values=rows[0]["features"],baseline=rows[0]["baseline"])
        self.assertAlmostEqual(sum(p),1.)
        self.assertTrue(diag["artifact"]["market_offset"])
        self.assertEqual(diag["market_logit_coefficient"],1.)
        self.assertNotIn("market_draw_logit",diag["artifact"]["features"])
        self.assertEqual(len(diag["artifact"]["features"]),5)
        self.assertEqual(len(diag["artifact"]["beta"]),11)

    def test_offset_learning_excludes_same_day_future_and_other_leagues(self):
        rows=self.training()
        keys=("low_balanced","goal_gap","xg_gap")
        before=fit(rows,league="la_liga",cutoff="2026-07-25",feature_keys=keys,market_offset=True)
        altered=deepcopy(rows)
        for r in altered:
            if r["date"]>="2026-07-25":
                r.update(y=1,market=[.05,.9,.05],features=dict.fromkeys(r["features"],999.))
        altered.append({**rows[0],"league":"ligue_1","y":1})
        self.assertEqual(before,fit(altered,league="la_liga",cutoff="2026-07-25",
                                   feature_keys=keys,market_offset=True))
        with self.assertRaisesRegex(ValueError,"provenance"):
            predict(rows[0]["features"],before,league="la_liga",cutoff="2026-07-26")

    def test_family_grouping_preserves_prior_mixture_and_poisson_origin(self):
        prior={"poisson":.3,"bayesian":.2,"elo":.3,"expert":.2}
        record={"models":{"poisson":[.4,.35,.25],"bayesian":[.42,.33,.25],
                          "elo":[.6,.2,.2],"expert":[.45,.3,.25]},"actual":1}
        rows,masses,groups=family_records([record],prior)
        self.assertIn("bayesian",groups["goal_distribution"])
        self.assertNotIn("bayesian",groups["handwritten_features"])
        expected=mixture(prior,record["models"])
        for a,b in zip(expected,mixture(masses,rows[0]["models"])):
            self.assertAlmostEqual(a,b)
        weights=fit_family_weights([record]*30,prior)
        self.assertAlmostEqual(sum(weights.values()),1.)
        self.assertAlmostEqual(weights["poisson"]/weights["bayesian"],1.5)
        for name, value in fit_family_weights([],prior).items():
            self.assertAlmostEqual(value,prior[name])
        with self.assertRaisesRegex(ValueError,"unknown_fusion_family_component"):
            family_records([],{"unknown":1.})


if __name__=="__main__":
    unittest.main()
