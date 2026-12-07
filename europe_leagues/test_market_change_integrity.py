"""盘口变盘必须保留方向、行边界和真实盘口网格。"""

import json
import shutil
import subprocess
import unittest

from domain.inference import InferencePipelineService
from domain.market_quality import assess_full_real_market
from okooo_save_snapshot import (
    _market_is_usable, _totals_needs_refetch,
    _parse_asian_on_current_page, _parse_totals_on_current_page, _parse_europe_on_current_page,
)


class TextBrowser:
    """离线执行真实采集JS，仅替代浏览器DOM与网络。"""

    def __init__(self, lines, cells=False):
        self.lines = lines
        self.cells = cells

    def eval_json(self, expression):
        prefix = """
const texts = JSON.parse(process.argv[1]);
const hasCells = JSON.parse(process.argv[2]);
const element = (text) => ({
  innerText:text, textContent:text, cloneNode(){return this;},
  querySelectorAll(selector){
    return hasCells && selector==='td,th' ? text.split(/\\s+/).map(element) : [];
  }, getAttribute(){return '';},
});
const rows = texts.map(element);
const document = {
  body:element(texts.join('\\n')), title:'',
  documentElement:{outerHTML:'<html><body>' + texts.join('\\n') + '</body></html>'},
  querySelectorAll(selector){return selector==='tr' ? rows : [];},
  querySelector(){return null;},
};
const window = {getComputedStyle(){return {display:'block',visibility:'visible'};}};
const location = {href:'offline://market'};
"""
        result = subprocess.run(
            ["node", "-e", prefix + "\nconsole.log(" + expression + ");",
             json.dumps(self.lines, ensure_ascii=False), json.dumps(self.cells)],
            text=True, capture_output=True, check=True, timeout=10,
        )
        return json.loads(result.stdout)


class TestMarketChangeIntegrity(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "采集JS离线执行需要Node")
    def test_asian_short_receive_keeps_sign(self):
        result = _parse_asian_on_current_page(TextBrowser([
            "B**365 1.88平/半1.98 1.98受平/半1.88 >",
        ]))
        self.assertEqual(result["initial"]["handicap_value"], -0.25)
        self.assertEqual(result["final"]["handicap_value"], 0.25)

    @unittest.skipUnless(shutil.which("node"), "采集JS离线执行需要Node")
    def test_asian_cells_do_not_drop_short_receive_prefix(self):
        result = _parse_asian_on_current_page(TextBrowser([
            "B**365 1.88 受平/半 1.98 1.98 受半球 1.88 >",
        ], cells=True))
        self.assertEqual(len(result["companies"]), 1)
        self.assertEqual(result["initial"]["handicap_value"], 0.25)
        self.assertEqual(result["final"]["handicap_value"], 0.5)

    @unittest.skipUnless(shutil.which("node"), "采集JS离线执行需要Node")
    def test_totals_does_not_parse_asian_or_neighbor_company(self):
        result = _parse_totals_on_current_page(TextBrowser([
            "B**365 1.88平/半1.98 1.98平/半1.88 >",
            "皇* 1.80平/半2.02 1.48受平/半2.72 >",
        ]))
        self.assertFalse(result.get("parsed", False))

    @unittest.skipUnless(shutil.which("node"), "采集JS离线执行需要Node")
    def test_real_totals_row_still_parses(self):
        result = _parse_totals_on_current_page(TextBrowser([
            "B**365 1.88 2.5 1.98 1.90 2.75 1.96 >",
        ]))
        self.assertTrue(result["parsed"])
        self.assertEqual(result["initial"]["line"], 2.5)
        self.assertEqual(result["final"]["line"], 2.75)

    @unittest.skipUnless(shutil.which("node"), "采集JS离线执行需要Node")
    def test_euro_does_not_complete_missing_endpoint_from_next_company(self):
        result = _parse_europe_on_current_page(TextBrowser([
            "Bet365 2.00 3.50 3.80",
            "Pinnacle 2.10 3.60 3.90 2.20 3.70 4.00",
        ]))
        self.assertTrue(result["parsed"])
        self.assertEqual({row["company"] for row in result["companies"]}, {"Pinnacle"})

    def test_receive_switch_is_not_favorite_handicap_deepening(self):
        service = object.__new__(InferencePipelineService)
        euro = {"initial": {"home": 2.0, "draw": 3.5, "away": 3.8},
                "final": {"home": 2.0, "draw": 3.5, "away": 3.8}}
        asian = {"initial": {"handicap": -0.25, "home_water": 1.8, "away_water": 2.0},
                 "final": {"handicap": 0.5, "home_water": 1.99, "away_water": 1.8}}
        sentiment = service.detect_market_movement_sentiment(euro, asian)
        self.assertNotIn("handicap_up_water_up", sentiment["signals"])
        pattern = service.classify_market_operation_pattern(
            european_odds=euro, asian_handicap=asian, market_sentiment=sentiment,
            ou_signal={"available": False}, kelly={},
        )
        self.assertNotIn("handicap_up_endorsed", pattern["corroboration_signals"])

    def test_same_depth_direction_switch_is_market_movement(self):
        service = object.__new__(InferencePipelineService)
        euro = {"initial": {"home": 2.0, "draw": 3.5, "away": 3.8},
                "final": {"home": 2.0, "draw": 3.5, "away": 3.8}}
        asian = {"initial": {"handicap": -0.25, "home_water": 1.9, "away_water": 1.9},
                 "final": {"handicap": 0.25, "home_water": 1.9, "away_water": 1.9}}
        sentiment = service.detect_market_movement_sentiment(euro, asian)
        pattern = service.classify_market_operation_pattern(
            european_odds=euro, asian_handicap=asian, market_sentiment=sentiment,
            ou_signal={"available": False}, kelly={},
        )
        self.assertEqual(pattern["pattern"], "handicap_move_ou_static")

    def test_quality_gate_rejects_fake_totals_line(self):
        for line in (2.12, 365, float("nan")):
            with self.subTest(line=line):
                result = assess_full_real_market({
                    "欧赔": {"final": {"home": 2.0, "draw": 3.5, "away": 3.8}},
                    "亚值": {"final": {"handicap": -0.25, "home_water": 1.9, "away_water": 1.9}},
                    "大小球": {"final": {"line": line, "over": 1.9, "under": 1.9}},
                })
                self.assertFalse(result["passed"])
                self.assertIn("大小球", result["missing_markets"])

    def test_common_odds_scaling_is_not_directional_support(self):
        service = object.__new__(InferencePipelineService)
        initial = {"home": 2.0, "draw": 3.5, "away": 3.8}
        euro = {"initial": initial, "final": {k: v * 0.9 for k, v in initial.items()}}
        sentiment = service.detect_market_movement_sentiment(euro)
        self.assertAlmostEqual(sentiment["favorite_probability_change"], 0.0)
        pattern = service.classify_market_operation_pattern(
            european_odds=euro, market_sentiment=sentiment,
            asian_handicap={"initial": {"handicap": -0.25}, "final": {"handicap": -0.25}},
        )
        self.assertNotIn("euro_fav_compressed_consensus", pattern["corroboration_signals"])

    def test_company_evidence_uses_only_complete_unique_pairs(self):
        service = object.__new__(InferencePipelineService)
        initial = {"home": 2.0, "draw": 3.5, "away": 3.8}
        final = {"home": 1.8, "draw": 3.6, "away": 4.2}
        result = service._euro_movement_evidence({
            "initial": initial, "final": final, "companies": [
                {"company": "A", "initial": initial, "final": final},
                {"company": "A", "initial": initial, "final": final},
                {"company": "99家平均", "initial": initial, "final": final},
                {"company": "B", "initial": initial},
                {"company": "C", "final": final},
                {"company": "D", "initial": initial, "final": final},
                {"company": "D", "initial": initial, "final": initial},
            ],
        })
        self.assertEqual(result["matched_company_count"], 1)
        self.assertEqual(result["ambiguous_companies"], ["D"])
        self.assertEqual(result["matched_probability_change"], result["probability_change"])
        self.assertFalse(result["company_evidence_used_for_weighting"])

    def test_invalid_totals_triggers_refetch_but_verification_does_not(self):
        for line in (2.12, 365, float("nan")):
            totals = {"parsed": True, "final": {"line": line, "over": 1.9, "under": 1.9}}
            self.assertFalse(_market_is_usable(totals))
            self.assertTrue(_totals_needs_refetch(totals))
        self.assertFalse(_totals_needs_refetch({"blocked": True}))
        self.assertFalse(_totals_needs_refetch({
            "final": {"line": 2.75, "over": 1.9, "under": 1.9}}))

    def test_gate_rejects_handicap_sign_conflicting_with_raw_row(self):
        market = {
            "欧赔": {"final": {"home": 2.0, "draw": 3.5, "away": 3.8}},
            "亚值": {"final": {"handicap": -0.5, "home_water": 1.9, "away_water": 1.9},
                     "companies": [{
                         "company": "A", "_matched_line": "A 1.90受平/半1.90 1.90受半球1.90",
                         "initial": {"handicap": -0.25}, "final": {"handicap": -0.5},
                     }]},
            "大小球": {"final": {"line": 2.5, "over": 1.9, "under": 1.9}},
        }
        gate = assess_full_real_market(market)
        self.assertFalse(gate["passed"])
        self.assertFalse(_market_is_usable(market["亚值"]))
        self.assertEqual(len(gate["asian_source_conflicts"]), 2)
        row = market["亚值"]["companies"][0]
        row["initial"]["handicap"], row["final"]["handicap"] = 0.25, 0.5
        market["亚值"]["final"]["handicap"] = 0.5
        self.assertTrue(assess_full_real_market(market)["passed"])
        self.assertTrue(_market_is_usable(market["亚值"]))
