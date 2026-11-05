"""德甲大小球 / 让球盘 EV 分层离线验证（同口径）。

背景：德甲比分命中率存在结构性天花板（高进球、高方差），继续调 λ / 分布函数
对"精确比分"无净收益。本脚本把探索方向转到 **EV/ROI**：不赌比分，而是用模型给出的
大小球（OU）与让球盘（AH）覆盖概率，对照澳客**收盘赔率**反解的市场隐含概率，按
"模型 edge = 模型概率 - 市场隐含概率"分层，逐层统计命中率与平注 ROI，定位有正期望的价值区间。

同口径约定（与 DOUBLE_CHANCE 那次 174 场 A/B 完全一致）：
  - OKOOO_REFRESH_LIVE=0 / ENABLE_PREDICTION_CACHE=0 / persist=False：只用本地快照，不联网、不落库；
  - 关闭 review-learning / RAG 注入，避免"用未来学习结果预测过去"的信息泄漏；
  - 模型侧概率一律从生产预测器输出的 expected_goals(主/客 λ) + 联赛 rho 重建
    Dixon-Coles 比分矩阵得到（与网页/比分投影同源），不另造模型。

样本：德甲快照(.okooo-scraper/snapshots/bundesliga/*.json) ∩ 已完赛结果
(teams_2025-26.md + teams_2026-27.md)，按 (赛季, 主队, 客队) 关联，要求快照同时含
OU 收盘(over/line/under) 与 AH 收盘(handicap/home_water/away_water)。

结算口径：
  - OU：整数/半线常规结算；.25/.75 线按半赢半输折算（子线各半仓）。
  - AH：让球盘覆盖概率按比分矩阵在净胜差上积分；.25/.75 让球线半赢半输折算，走盘(push)退本。
  - ROI：平注 1 单位，赢得 (赔率-1)，输 -1，走盘 0；半赢半输取两子线均值。
"""

from __future__ import annotations

import glob
import json
import os
import re
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

os.environ.setdefault("OKOOO_REFRESH_LIVE", "0")
os.environ.setdefault("ENABLE_PREDICTION_CACHE", "0")
os.environ.setdefault("ENABLE_TEAM_CONTEXT", "0")
os.environ.setdefault("SEASON", "2026-27")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from enhanced_prediction_workflow import EnhancedPredictor  # noqa: E402
from okooo_live_snapshot import extract_current_odds  # noqa: E402
from ml_prediction_models import DixonColesModel  # noqa: E402
from domain.constants import resolve_rho  # noqa: E402

LEAGUE = "bundesliga"
SNAP_DIR = os.path.join(BASE_DIR, ".okooo-scraper", "snapshots", LEAGUE)
SOT_FILES = [
    os.path.join(BASE_DIR, LEAGUE, "teams_2025-26.md"),
    os.path.join(BASE_DIR, LEAGUE, "teams_2026-27.md"),
]
MAX_GOALS = 10  # 比分矩阵上限；德甲高进球需比默认 6 更宽以免截断大球尾部
# edge 分层边界（模型概率 - 市场隐含概率）
EDGE_BINS = [
    ("edge≥+0.10", 0.10, 1.01),
    ("+0.05~+0.10", 0.05, 0.10),
    ("+0.02~+0.05", 0.02, 0.05),
    ("-0.02~+0.02", -0.02, 0.02),
    ("-0.05~-0.02", -0.05, -0.02),
    ("edge<-0.05", -1.01, -0.05),
]


# ----------------------------- 数据装载 -----------------------------

def _season_of(date_str: str) -> str:
    y, m = int(date_str[:4]), int(date_str[5:7])
    return f"{y}-{str(y + 1)[2:]}" if m >= 7 else f"{y - 1}-{str(y)[2:]}"


def load_results() -> Dict[Tuple[str, str, str], Dict[str, int]]:
    """从 SoT md 读取 (赛季, 主队, 客队) -> {hg, ag} 的已完赛结果索引。"""
    row_re = re.compile(
        r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*([^|]*?)\s*\|\s*([^|]+?)\s*\|"
        r"\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]*?)\s*\|\s*$",
        re.M,
    )
    out: Dict[Tuple[str, str, str], Dict[str, int]] = {}
    for path in SOT_FILES:
        if not os.path.exists(path):
            continue
        text = open(path, encoding="utf-8").read()
        for date, _time, home, score, away, _note in row_re.findall(text):
            score = score.strip()
            if not re.match(r"^\d+-\d+$", score):
                continue
            hg, ag = (int(x) for x in score.split("-"))
            out[(_season_of(date), home.strip(), away.strip())] = {"hg": hg, "ag": ag, "date": date}
    return out


def load_samples(results: Dict) -> List[Dict]:
    """快照 ∩ 结果，要求含 OU + AH 收盘赔率。返回逐场样本 dict。"""
    samples = []
    for path in sorted(glob.glob(os.path.join(SNAP_DIR, "*.json"))):
        if os.path.basename(path).startswith("teams_"):
            continue
        try:
            snap = json.load(open(path, encoding="utf-8"))
        except Exception:
            continue
        date = str(snap.get("match_date") or "")
        if len(date) < 7:
            continue
        ou = (snap.get("大小球") or {}).get("final") or {}
        ah = (snap.get("亚值") or {}).get("final") or {}
        if not (ou.get("over") and ou.get("line") is not None
                and ah.get("home_water") and ah.get("handicap") is not None):
            continue
        home = str(snap.get("home_team") or "").strip()
        away = str(snap.get("away_team") or "").strip()
        key = (_season_of(date), home, away)
        res = results.get(key)
        if not res:
            continue
        samples.append({
            "path": path, "snap": snap, "home": home, "away": away,
            "date": date, "season": key[0], "hg": res["hg"], "ag": res["ag"],
            "ou_odds": ou, "ah_odds": ah,
        })
    return samples


# ----------------------------- 概率与结算 -----------------------------

def score_matrix(home_lambda: float, away_lambda: float, rho: float) -> Dict[Tuple[int, int], float]:
    """用生产口径 Dixon-Coles 重建比分矩阵（与网页比分投影同源）。"""
    dc = DixonColesModel(rho=rho)
    probs = dc.predict_with_dixon_coles(max(0.05, home_lambda), max(0.05, away_lambda), max_goals=MAX_GOALS)
    sp = probs["score_probs"]
    matrix: Dict[Tuple[int, int], float] = {}
    for score, p in sp.items():
        h, a = score.split("-")
        matrix[(int(h), int(a))] = p
    return matrix


def prob_over(matrix: Dict[Tuple[int, int], float], line: float) -> Tuple[float, float, float]:
    """给定单一整/半线的 over/under/push 概率（总进球 vs line）。"""
    over = under = push = 0.0
    for (h, a), p in matrix.items():
        tot = h + a
        if tot > line:
            over += p
        elif tot < line:
            under += p
        else:
            push += p
    return over, under, push


def ou_settle(matrix: Dict, line: float, side: str, odds: float, actual_total: int) -> Tuple[float, float]:
    """返回 (模型该 side 概率, 平注收益)。支持 .25/.75 半线折算。

    side: 'over' or 'under'. odds: 该 side 收盘赔率. 收益：赢 odds-1，输 -1，走盘 0。
    半线(.25/.75)：拆成相邻两条子线各半仓，取均值。
    """
    frac = round(line - int(line), 2)
    if frac in (0.25, 0.75):
        lo = line - 0.25
        hi = line + 0.25
        p_lo, pnl_lo = ou_settle(matrix, lo, side, odds, actual_total)
        p_hi, pnl_hi = ou_settle(matrix, hi, side, odds, actual_total)
        return (p_lo + p_hi) / 2, (pnl_lo + pnl_hi) / 2
    over, under, push = prob_over(matrix, line)
    model_p = over if side == "over" else under
    # 结算
    if actual_total == line:  # 整线走盘
        return model_p, 0.0
    win = (actual_total > line) if side == "over" else (actual_total < line)
    return model_p, (odds - 1.0) if win else -1.0


def prob_home_cover(matrix: Dict, handicap: float) -> Tuple[float, float, float]:
    """主队让球盘覆盖概率。handicap 为主队让球数（负=主让，正=主受让）。

    净胜差 diff = hg - ag。主队"赢盘"条件：diff + handicap > 0；走盘：==0；输盘：<0。
    返回 (主赢盘, 走盘, 主输盘) 概率（仅对整/半线有效；.25/.75 由上层拆分）。
    """
    home_win = push = home_lose = 0.0
    for (h, a), p in matrix.items():
        margin = (h - a) + handicap
        if margin > 0:
            home_win += p
        elif margin == 0:
            push += p
        else:
            home_lose += p
    return home_win, push, home_lose


def ah_settle(matrix: Dict, handicap: float, side: str, odds: float, hg: int, ag: int) -> Tuple[float, float]:
    """让球盘结算。side: 'home'/'away'. handicap: 主队让球数.

    支持 .25/.75 半盘：拆成相邻两条整/半盘子线各半仓。
    """
    frac = round(abs(handicap - int(handicap)), 2)
    if frac in (0.25, 0.75):
        lo = handicap - 0.25
        hi = handicap + 0.25
        p_lo, pnl_lo = ah_settle(matrix, lo, side, odds, hg, ag)
        p_hi, pnl_hi = ah_settle(matrix, hi, side, odds, hg, ag)
        return (p_lo + p_hi) / 2, (pnl_lo + pnl_hi) / 2
    home_win, push, home_lose = prob_home_cover(matrix, handicap)
    model_p = home_win if side == "home" else home_lose
    margin = (hg - ag) + handicap
    if margin == 0:  # 走盘退本
        return model_p, 0.0
    if side == "home":
        win = margin > 0
    else:
        win = margin < 0
    return model_p, (odds - 1.0) if win else -1.0


def devig_two_way(odds_a: float, odds_b: float) -> Tuple[float, float]:
    """两路赔率去水（比例法）反解市场隐含概率。"""
    ia, ib = 1.0 / odds_a, 1.0 / odds_b
    s = ia + ib
    return ia / s, ib / s


# ----------------------------- 主流程 -----------------------------

def build_predictor() -> EnhancedPredictor:
    p = EnhancedPredictor(base_dir=BASE_DIR)
    # 关闭学习/RAG 注入，杜绝信息泄漏（同 DOUBLE_CHANCE A/B 口径）
    p.review_learning_service.build_prediction_context = lambda **_kw: {"available": False}
    p.rag_service.retrieve_match_memory = (
        lambda **_kw: {"summary": {}, "similar_cases": [], "market_cases": [], "upset_cases": []}
    )
    p.rag_service.build_lightweight_decision = lambda **_kw: {}
    return p


def collect_bets(samples: List[Dict], predictor: EnhancedPredictor) -> Dict[str, List[Dict]]:
    """对每场分别产出 OU 和 AH 两个市场的下注记录（含 edge / 命中 / pnl）。"""
    rho = resolve_rho(LEAGUE)
    bets = {"OU": [], "AH": []}
    for i, s in enumerate(samples, 1):
        snap = s["snap"]
        try:
            r = predictor.predict_match(
                home_team=s["home"], away_team=s["away"], league_code=LEAGUE,
                match_date=s["date"], current_odds=extract_current_odds(snap),
                match_id=str(snap.get("match_id") or ""), force_refresh_odds=False,
                persist=False,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"  [skip] {s['home']} vs {s['away']}: {exc}", file=sys.stderr)
            continue
        if r.get("prediction_blocked"):
            continue
        eg = r.get("expected_goals") or {}
        hl, al = float(eg.get("home") or 0.0), float(eg.get("away") or 0.0)
        if hl <= 0 or al <= 0:
            continue
        matrix = score_matrix(hl, al, rho)
        hg, ag, tot = s["hg"], s["ag"], s["hg"] + s["ag"]

        # ---- OU：选模型概率更高一侧下注 ----
        ou = s["ou_odds"]
        line = float(ou["line"])
        over_odds, under_odds = float(ou["over"]), float(ou["under"])
        p_over, _ = ou_settle(matrix, line, "over", over_odds, tot)
        p_under, _ = ou_settle(matrix, line, "under", under_odds, tot)
        mkt_over, mkt_under = devig_two_way(over_odds, under_odds)
        side = "over" if (p_over - mkt_over) >= (p_under - mkt_under) else "under"
        model_p = p_over if side == "over" else p_under
        mkt_p = mkt_over if side == "over" else mkt_under
        odds = over_odds if side == "over" else under_odds
        _, pnl = ou_settle(matrix, line, side, odds, tot)
        won = pnl > 0
        bets["OU"].append({
            "edge": model_p - mkt_p, "pnl": pnl, "won": won, "push": abs(pnl) < 1e-9,
            "side": side, "model_p": model_p, "mkt_p": mkt_p, "odds": odds,
            "match": f"{s['home']} vs {s['away']}", "score": f"{hg}-{ag}", "line": line,
            "season": s["season"], "date": s["date"],
        })

        # ---- AH：选模型覆盖概率更高一侧下注 ----
        ah = s["ah_odds"]
        handicap = float(ah["handicap"])  # 主队让球数（负=主让）
        home_odds, away_odds = float(ah["home_water"]), float(ah["away_water"])
        p_home, _ = ah_settle(matrix, handicap, "home", home_odds, hg, ag)
        p_away, _ = ah_settle(matrix, handicap, "away", away_odds, hg, ag)
        mkt_home, mkt_away = devig_two_way(home_odds, away_odds)
        aside = "home" if (p_home - mkt_home) >= (p_away - mkt_away) else "away"
        amodel_p = p_home if aside == "home" else p_away
        amkt_p = mkt_home if aside == "home" else mkt_away
        aodds = home_odds if aside == "home" else away_odds
        _, apnl = ah_settle(matrix, handicap, aside, aodds, hg, ag)
        awon = apnl > 0
        bets["AH"].append({
            "edge": amodel_p - amkt_p, "pnl": apnl, "won": awon, "push": abs(apnl) < 1e-9,
            "side": aside, "model_p": amodel_p, "mkt_p": amkt_p, "odds": aodds,
            "match": f"{s['home']} vs {s['away']}", "score": f"{hg}-{ag}", "handicap": handicap,
            "season": s["season"], "date": s["date"],
        })
        if i % 40 == 0:
            print(f"  ...已处理 {i}/{len(samples)} 场", file=sys.stderr)
    return bets


def stratify(bets: List[Dict]) -> List[Dict]:
    rows = []
    for name, lo, hi in EDGE_BINS:
        grp = [b for b in bets if lo <= b["edge"] < hi]
        n = len(grp)
        if n == 0:
            rows.append({"bin": name, "n": 0})
            continue
        settled = [b for b in grp if not b["push"]]  # 走盘不计入命中率分母
        wins = sum(1 for b in settled if b["won"])
        roi = sum(b["pnl"] for b in grp) / n
        rows.append({
            "bin": name, "n": n,
            "hit": wins, "hit_pct": round(wins / len(settled) * 100, 1) if settled else 0.0,
            "settled": len(settled), "roi_pct": round(roi * 100, 1),
        })
    return rows


def print_report(title: str, bets: List[Dict]) -> None:
    n = len(bets)
    if n == 0:
        print(f"\n### {title}: 无样本")
        return
    settled = [b for b in bets if not b["push"]]
    wins = sum(1 for b in settled if b["won"])
    roi = sum(b["pnl"] for b in bets) / n
    print(f"\n### {title}  (N={n})")
    print(f"整体：命中 {wins}/{len(settled)} = {wins/len(settled)*100:.1f}%   平注ROI = {roi*100:+.1f}%")
    print(f"{'edge分层':<13}{'N':>5}{'命中':>9}{'命中率':>9}{'ROI':>9}")
    print("-" * 46)
    for row in stratify(bets):
        if row["n"] == 0:
            print(f"{row['bin']:<13}{0:>5}{'—':>9}{'—':>9}{'—':>9}")
            continue
        print(f"{row['bin']:<13}{row['n']:>5}{row['hit']}/{row['settled']:<4}"
              f"{row['hit_pct']:>7.1f}%{row['roi_pct']:>+8.1f}%")


# ----------------------------- 时间切分验证 -----------------------------

def _perf(bets: List[Dict]) -> Dict:
    """给定一组下注记录，算 N/命中率/平注ROI。"""
    n = len(bets)
    settled = [b for b in bets if not b["push"]]
    wins = sum(1 for b in settled if b["won"])
    roi = sum(b["pnl"] for b in bets) / n if n else 0.0
    return {
        "n": n, "settled": len(settled), "wins": wins,
        "hit_pct": round(wins / len(settled) * 100, 1) if settled else 0.0,
        "roi_pct": round(roi * 100, 1),
    }


def _apply_threshold(bets: List[Dict], thr: float) -> List[Dict]:
    return [b for b in bets if b["edge"] >= thr]


def _best_threshold_on(train: List[Dict], grid: List[float], min_n: int) -> Optional[float]:
    """在训练段按 ROI 选最优 edge 门槛（要求样本量 >= min_n），无满足项返回 None。"""
    best_thr, best_roi = None, None
    for thr in grid:
        picked = _apply_threshold(train, thr)
        if len(picked) < min_n:
            continue
        roi = _perf(picked)["roi_pct"]
        if best_roi is None or roi > best_roi:
            best_roi, best_thr = roi, thr
    return best_thr


def time_split_validation(bets: List[Dict], market: str) -> None:
    """AH edge 门槛的时间切分（样本外）验证，检验是否为回填过拟合。

    三重检验：
      (A) 预注册门槛(edge≥+0.05)按时间前后切，只在"未来段"结算——不用测试段选参；
      (B) 训练段选最优门槛 → 测试段应用（诚实的过拟合暴露检验）；
      (C) 赛季外推：用 25-26 训练/选门槛 → 26-27 纯样本外结算。
    """
    data = sorted(bets, key=lambda b: b["date"])
    print("\n" + "=" * 60)
    print(f"【时间切分验证 · {market}】检验 edge 门槛是否回填过拟合")
    print("=" * 60)

    PRE_THR = 0.05  # 预注册门槛（来自池化探索，此处仅做样本外确认）
    grid = [round(x, 3) for x in [0.0, 0.02, 0.03, 0.05, 0.07, 0.10]]

    # (A) 预注册门槛 · 滚动前后切（60/40、70/30、80/20）
    print(f"\n(A) 预注册门槛 edge≥+{PRE_THR:.2f}：训练段仅定义规则，测试段样本外结算")
    print(f"{'切分':<10}{'训练ROI':>10}{'测试N':>8}{'测试命中':>10}{'测试ROI':>10}")
    print("-" * 48)
    for frac in (0.6, 0.7, 0.8):
        cut = int(len(data) * frac)
        train, test = data[:cut], data[cut:]
        tr = _perf(_apply_threshold(train, PRE_THR))
        te = _perf(_apply_threshold(test, PRE_THR))
        print(f"{int(frac*100)}/{int((1-frac)*100):<7}{tr['roi_pct']:>+9.1f}%"
              f"{te['n']:>8}{te['hit_pct']:>9.1f}%{te['roi_pct']:>+9.1f}%")

    # (B) 训练段选最优门槛 → 测试段应用（暴露"选参过拟合"）
    print("\n(B) 训练段按ROI选最优门槛 → 测试段样本外应用（暴露选参过拟合）")
    print(f"{'切分':<10}{'选中门槛':>10}{'训练ROI':>10}{'测试N':>8}{'测试ROI':>10}")
    print("-" * 50)
    for frac in (0.6, 0.7, 0.8):
        cut = int(len(data) * frac)
        train, test = data[:cut], data[cut:]
        thr = _best_threshold_on(train, grid, min_n=max(20, int(len(train) * 0.1)))
        if thr is None:
            print(f"{int(frac*100)}/{int((1-frac)*100):<7}{'—':>10}")
            continue
        tr = _perf(_apply_threshold(train, thr))
        te = _perf(_apply_threshold(test, thr))
        print(f"{int(frac*100)}/{int((1-frac)*100):<7}{thr:>+9.2f}{tr['roi_pct']:>+9.1f}%"
              f"{te['n']:>8}{te['roi_pct']:>+9.1f}%")

    # (C) 赛季外推：25-26 训练 → 26-27 样本外
    print("\n(C) 赛季外推：25-26 训练/选门槛 → 26-27 纯样本外")
    train = [b for b in data if b["season"] == "2025-26"]
    test = [b for b in data if b["season"] == "2026-27"]
    thr = _best_threshold_on(train, grid, min_n=30)
    for label, thr_use in [(f"预注册 +{PRE_THR:.2f}", PRE_THR), (f"训练选优 {thr:+.2f}" if thr is not None else "训练选优 —", thr)]:
        if thr_use is None:
            continue
        tr = _perf(_apply_threshold(train, thr_use))
        te = _perf(_apply_threshold(test, thr_use))
        print(f"  门槛[{label}]  25-26训练 ROI {tr['roi_pct']:+.1f}%(N={tr['n']})"
              f"  →  26-27样本外 ROI {te['roi_pct']:+.1f}% 命中 {te['hit_pct']:.1f}%(N={te['n']})")


def ou_deep_dive(ou_bets: List[Dict]) -> None:
    """深挖 OU 信号：定位 edge 到底住在哪一侧 / 哪档盘口 / 是否跨赛季稳。

    德甲右偏厚尾 → 怀疑价值是单边的（over 侧）。这里三刀切开：
      (1) 按下注侧 over / under 各自的命中率与 ROI；
      (2) 按盘口线档 (≤2.5 / 3.0 / ≥3.5) 看价值随总进球预期的分布；
      (3) 对 over-only 与 under-only 子集各跑跨赛季 hold-out（预注册 edge≥+0.02）。
    """
    print("\n" + "=" * 60)
    print("【OU 深挖】信号住在哪一侧 / 哪档盘口 / 是否跨赛季稳")
    print("=" * 60)

    # (1) 按下注侧拆
    print("\n(1) 按下注侧拆分（全样本）")
    print(f"{'侧':<8}{'N':>5}{'命中':>9}{'命中率':>9}{'ROI':>9}")
    print("-" * 42)
    for side in ("over", "under"):
        grp = [b for b in ou_bets if b["side"] == side]
        pf = _perf(grp)
        label = "大球 over" if side == "over" else "小球 under"
        if pf["n"] == 0:
            print(f"{label:<8}{0:>5}{'—':>9}{'—':>9}{'—':>9}")
            continue
        print(f"{label:<8}{pf['n']:>5}{pf['wins']}/{pf['settled']:<4}"
              f"{pf['hit_pct']:>7.1f}%{pf['roi_pct']:>+8.1f}%")

    # (2) 按盘口线档拆
    print("\n(2) 按盘口线档拆分（全样本）")
    print(f"{'线档':<10}{'N':>5}{'命中率':>9}{'ROI':>9}")
    print("-" * 34)
    def _bucket(line: float) -> str:
        if line <= 2.5:
            return "≤2.5"
        if line < 3.5:
            return "2.75~3.25"
        return "≥3.5"
    for bucket in ("≤2.5", "2.75~3.25", "≥3.5"):
        grp = [b for b in ou_bets if _bucket(b["line"]) == bucket]
        pf = _perf(grp)
        if pf["n"] == 0:
            print(f"{bucket:<10}{0:>5}{'—':>9}{'—':>9}")
            continue
        print(f"{bucket:<10}{pf['n']:>5}{pf['hit_pct']:>7.1f}%{pf['roi_pct']:>+8.1f}%")

    # (3) 单侧子集的跨赛季 hold-out（预注册 edge≥+0.02）
    PRE = 0.02
    print(f"\n(3) 单侧子集跨赛季 hold-out（预注册 edge≥+{PRE:.2f}）")
    print("    25-26 训练观察 → 26-27 纯样本外")
    for side, label in (("over", "大球 over"), ("under", "小球 under")):
        sub = sorted([b for b in ou_bets if b["side"] == side], key=lambda b: b["date"])
        tr = _perf(_apply_threshold([b for b in sub if b["season"] == "2025-26"], PRE))
        te = _perf(_apply_threshold([b for b in sub if b["season"] == "2026-27"], PRE))
        print(f"  {label}：25-26 ROI {tr['roi_pct']:+.1f}%(N={tr['n']})"
              f"  →  26-27样本外 ROI {te['roi_pct']:+.1f}% 命中 {te['hit_pct']:.1f}%(N={te['n']})")


def main() -> int:
    results = load_results()
    samples = load_samples(results)
    print(f"对齐样本：{len(samples)} 场（德甲 快照∩已完赛，含 OU+AH 收盘）", file=sys.stderr)
    seasons = defaultdict(int)
    for s in samples:
        seasons[s["season"]] += 1
    for k in sorted(seasons):
        print(f"  {k}: {seasons[k]} 场", file=sys.stderr)
    if not samples:
        return 1
    predictor = build_predictor()
    bets = collect_bets(samples, predictor)

    print("=" * 60)
    print("德甲 大小球 / 让球盘 EV 分层离线验证（同口径，收盘赔率结算）")
    print("=" * 60)
    print_report("大小球 OU（模型 edge 更大一侧下注）", bets["OU"])
    print_report("让球盘 AH（模型 edge 更大一侧下注）", bets["AH"])

    # 26-27 单季切片（样本小，仅作方向对照，不作结论）
    print("\n" + "=" * 60)
    print("【对照】仅 26-27 赛季切片")
    print("=" * 60)
    print_report("OU · 26-27", [b for b in bets["OU"] if b["season"] == "2026-27"])
    print_report("AH · 26-27", [b for b in bets["AH"] if b["season"] == "2026-27"])

    # 时间切分（样本外）验证：确认 AH edge 门槛不是回填过拟合；OU 作对照
    time_split_validation(bets["AH"], "让球盘 AH")
    time_split_validation(bets["OU"], "大小球 OU")

    # 方案B 深挖：把 OU 信号按侧/盘口/单侧跨赛季 hold-out 拆开
    ou_deep_dive(bets["OU"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
