"""共享证据必须在每条父边核验时间与联赛，临时账本不伪装真实样本。"""
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory
import unittest

from domain.evidence_dependencies import feature_dependency_gate
from storage.revisions import RevisionRepository
from test_native_fixture_helpers import native_leaf, native_clock


class FeatureDependencyEdgesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.records = RevisionRepository(self.tmp.name)
        self.at = datetime.now(timezone.utc) - timedelta(hours=1)

    def node(self, name, *, children=None, league="la_liga", minutes=0):
        at = self.at + timedelta(minutes=minutes)
        when = at.isoformat()
        if not children:
            return native_leaf(self.records, {"fixture_id": name, "league": league,
                "season": "2019-20", "home_team": "A", "away_team": "B",
                "kickoff": "2020-01-01T08:00:00+00:00", "status": "finished"}, at=at)
        with native_clock(at):
            return self.records.append("feature_evidence", name, {
                "league": league, "verified": True, "match_date": "2020-01-01",
                "event_time": when, "first_seen_at": when, "available_at": when,
                "dependencies": children})

    def gate(self, root):
        return feature_dependency_gate(self.records, root,
            as_of=datetime.now(timezone.utc).isoformat(), cutoff_date="2030-01-01")

    def test_shared_leaf_after_second_parent_rejected_in_both_orders(self):
        leaf = self.node("leaf", minutes=10)
        valid = self.node("valid", children=[leaf], minutes=20)
        invalid = self.node("invalid", children=[leaf], minutes=5)
        for index, parents in enumerate(([valid, invalid], [invalid, valid])):
            with self.subTest(order=index):
                root = self.node("root-" + str(index), children=parents, minutes=30)
                gate = self.gate(root)
                self.assertFalse(gate["passed"], gate)
                self.assertIn("dependency_available_after_parent", gate["errors"])

    def test_shared_leaf_forged_second_edge_identity_rejected(self):
        leaf = self.node("leaf")
        valid = self.node("valid", children=[leaf], minutes=10)
        forged = {**leaf, "kind": "feature_evidence", "entity": "wrong-entity"}
        invalid = self.node("invalid", children=[forged], minutes=10)
        root = self.node("root", children=[valid, invalid], minutes=20)
        gate = self.gate(root)
        self.assertFalse(gate["passed"], gate)
        self.assertIn("dependency_binding_or_recorded_time_invalid", gate["errors"])

    def test_unregistered_parents_cannot_qualify_shared_leaf(self):
        leaf = self.node("leaf")
        parents = [self.node(name, children=[leaf], minutes=10) for name in ("a", "b")]
        root = self.node("root", children=parents, minutes=20)
        gate = self.gate(root)
        self.assertFalse(gate["passed"], gate)
        self.assertIn("dependency_feature_transform_unqualified:feature_transform_receipt_missing", gate["errors"])
        self.assertEqual(len(gate["bindings"]), 9)
        self.assertEqual(len({ref["record_id"] for ref in gate["bindings"]}), 9)
