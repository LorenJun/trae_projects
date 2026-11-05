"""德甲「爆冷知识改判门控」离线验证（跨赛季时间切分）。

背景：`serie_a_upset_knowledge_retry_gate`（domain/inference_upset.py）目前被硬门控成
只对意甲生效——它把「软主(主胜居前但主客概率差极小、平/客概率不低)」在爆冷知识足够强时
沿 home_win → draw(+0.012)/away(+0.046) 挪概率并重排，专治「预主胜→实平局/实客胜」这类失手。
方案1：给德甲也打开这条改判。但直接删联赛判断是**空操作**——该门控的触发前置还依赖
意甲专属的 review/draw-guard 信号(如 'review-league-serie-a-soft-draw-away-blocked-home-top')。

因此本脚本先做**同口径离线验证**：用生产预测器逐场跑德甲(OKOOO_REFRESH_LIVE=0/
ENABLE_PREDICTION_CACHE=0/persist=False)，拿到每场 final_probabilities 与
upset_potential(knowledge_score/similar_cases/case_knowledge/historical result_rates)，
把意甲门控里**联赛无关的那层判据**（软主形状 + 知识强度 + 历史反转率）原样复刻到德甲，
命中即施加与意甲**完全相同**的 draw/away shift 重排，比较 baseline vs 改判后的 1X2 命中。

按上次 AH 过拟合的教训，重点看**跨赛季 hold-out**：25-26 训练观察 / 26-27 纯样本外。
只有样本外为正才建议实装。
"""

from __future__ import annotations

import glob
import json
import os
import re
import sys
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

LEAGUE = "bundesliga"
SNAP_DIR = os.path.join(BASE_DIR, ".okooo-scraper", "snapshots", LEAGUE)
SOT_FILES = [
    os.path.join(BASE_DIR, LEAGUE, "teams_2025-26.md"),
    os.path.join(BASE_DIR, LEAGUE, "teams_2026-27.md"),
]

# 与意甲门控完全一致的 shift（domain/inference_upset.py:271-272）
DRAW_SHIFT = 0.012
AWAY_SHIFT = 0.046


# ----------------------------- 数据装载 -----------------------------

def _season_of(date_str: str) -> str:
    y, m = int(date_str[:4]), int(date_str[5:7])
    return f"{y}-{str(y + 1)[2:]}" if m >= 7 else f"{y - 1}-{str(y)[2:]}"


def load_results() -> Dict[Tuple[str, str, str], Dict]:
    row_re = re.compile(
        r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*([^|]*?)\s*\|\s*([^|]+?)\s*\|"
        r"\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]*?)\s*\|\s*$",
        re.M,
    )
    out: Dict[Tuple[str, str, str], Dict] = {}
    for path in SOT_FILES:
        if not os.path.exists(path):
            continue
        for date, _t, home, score, away, _note in row_re.findall(open(path, encoding="utf-8").read()):
            score = score.strip()
            if not re.match(r"^\d+-\d+$", score):
                continue
            hg, ag = (int(x) for x in score.split("-"))
            actual = "主胜" if hg > ag else ("客胜" if ag > hg else "平局")
            out[(_season_of(date), home.strip(), away.strip())] = {"actual": actual, "date": date}
    return out


def load_samples(results: Dict) -> List[Dict]:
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
        home = str(snap.get("home_team") or "").strip()
        away = str(snap.get("away_team") or "").strip()
        res = results.get((_season_of(date), home, away))
        if not res:
            continue
        samples.append({
            "snap": snap, "home": home, "away": away, "date": date,
            "season": _season_of(date), "actual": res["actual"],
        })
    return samples


# ----------------------------- 门控复刻 -----------------------------

def _shift_home_to_targets(p: Dict[str, float], draw_shift: float, away_shift: float) -> Dict[str, float]:
    """复刻 postprocess_utils._shift_from_side_to_targets(from_key='home_win')。"""
    updated = dict(p)
    total = max(0.0, draw_shift) + max(0.0, away_shift)
    available = max(0.0, float(updated.get("home_win") or 0.0) - 0.02)
    actual = min(total, available)
    if actual <= 0 or total <= 0:
        return _norm(updated)
    scale = actual / total
    updated["home_win"] = max(0.0, float(updated.get("home_win") or 0.0) - actual)
    updated["draw"] = float(updated.get("draw") or 0.0) + max(0.0, draw_shift) * scale
    updated["away_win"] = float(updated.get("away_win") or 0.0) + max(0.0, away_shift) * scale
    return _norm(updated)


def _norm(p: Dict[str, float]) -> Dict[str, float]:
    h, d, a = (float(p.get(k) or 0.0) for k in ("home_win", "draw", "away_win"))
    s = h + d + a
    if s <= 0:
        return {"home_win": 0.0, "draw": 0.0, "away_win": 0.0}
    return {"home_win": h / s, "draw": d / s, "away_win": a / s}


def _argmax(p: Dict[str, float]) -> str:
    return {"home_win": "主胜", "draw": "平局", "away_win": "客胜"}[
        max(("home_win", "draw", "away_win"), key=lambda k: p.get(k) or 0.0)
    ]


def gate_eligible(fp: Dict[str, float], up: Dict, main_pred: str) -> Tuple[bool, str]:
    """复刻意甲门控中「联赛无关」的判据：软主形状 + 知识强度 + 历史反转率。

    去掉意甲专属的 review/draw-guard 信号前置（那是意甲特化的进入路径），
    保留其决策实质——它本质是在识别「被高估的软主」。
    """
    if main_pred not in ("主胜", "平局"):
        return False, "not_home_or_draw_top"
    p_h = float(fp.get("home_win") or 0.0)
    p_d = float(fp.get("draw") or 0.0)
    p_a = float(fp.get("away_win") or 0.0)
    # 概率形状：软主（主客概率差极小、平/客概率均不低）—— 与意甲门控 236 行同阈值
    if p_d < 0.36 or p_a < 0.22 or (p_h - p_d) > 0.025:
        return False, "probability_shape_not_retryable"
    rsd = up.get("risk_score_detail") if isinstance(up.get("risk_score_detail"), dict) else {}
    knowledge_score = float(rsd.get("knowledge_score") or 0.0)
    similar_cases = int(up.get("similar_cases_count") or 0)
    ck = up.get("case_knowledge") if isinstance(up.get("case_knowledge"), dict) else {}
    ck_avail = bool(ck.get("available"))
    hor = up.get("historical_odds_reference") if isinstance(up.get("historical_odds_reference"), dict) else {}
    summ = hor.get("summary") if isinstance(hor.get("summary"), dict) else {}
    rr = summ.get("result_rates") if isinstance(summ.get("result_rates"), dict) else {}
    reverse_rate = (1.0 - float(rr.get("主胜") or 0.0)) if rr else 0.0
    cold_rate = float(summ.get("cold_result_rate") or 0.0)
    # 知识强度 —— 与意甲门控 260 行一致
    if knowledge_score < 16.0 and not (similar_cases >= 1 and ck_avail):
        return False, "knowledge_signal_weak"
    # 历史反转率 —— 与意甲门控 263 行一致
    if 0 < reverse_rate < 0.55 and cold_rate < 0.35 and knowledge_score < 18.0:
        return False, "historical_reverse_rate_weak"
    return True, "eligible"


# ----------------------------- 主流程 -----------------------------

def build_predictor() -> EnhancedPredictor:
    p = EnhancedPredictor(base_dir=BASE_DIR)
    p.review_learning_service.build_prediction_context = lambda **_kw: {"available": False}
    p.rag_service.retrieve_match_memory = (
        lambda **_kw: {"summary": {}, "similar_cases": [], "market_cases": [], "upset_cases": []}
    )
    p.rag_service.build_lightweight_decision = lambda **_kw: {}
    return p


def collect(samples: List[Dict], predictor: EnhancedPredictor) -> List[Dict]:
    rows = []
    for i, s in enumerate(samples, 1):
        snap = s["snap"]
        try:
            r = predictor.predict_match(
                home_team=s["home"], away_team=s["away"], league_code=LEAGUE,
                match_date=s["date"], current_odds=extract_current_odds(snap),
                match_id=str(snap.get("match_id") or ""), force_refresh_odds=False, persist=False,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"  [skip] {s['home']} vs {s['away']}: {exc}", file=sys.stderr)
            continue
        if r.get("prediction_blocked"):
            continue
        fp = _norm(r.get("final_probabilities") or {})
        base_pred = _argmax(fp)
        up = r.get("upset_potential") or {}
        eligible, reason = gate_eligible(fp, up, base_pred)
        # 诊断：软主候选（主胜居前 + 平/客都不低），看形状门是否是瓶颈
        p_h, p_d, p_a = fp["home_win"], fp["draw"], fp["away_win"]
        soft_home = base_pred == "主胜" and p_d >= 0.30 and p_a >= 0.18
        new_pred = base_pred
        if eligible:
            new_fp = _shift_home_to_targets(fp, DRAW_SHIFT, AWAY_SHIFT)
            new_pred = _argmax(new_fp)
        rows.append({
            "season": s["season"], "date": s["date"], "actual": s["actual"],
            "base_pred": base_pred, "new_pred": new_pred,
            "eligible": eligible, "reason": reason, "changed": new_pred != base_pred,
            "soft_home": soft_home, "p_h": p_h, "p_d": p_d, "p_a": p_a,
            "match": f"{s['home']} vs {s['away']}",
        })
        if i % 40 == 0:
            print(f"  ...{i}/{len(samples)}", file=sys.stderr)
    return rows


def report(title: str, rows: List[Dict]) -> None:
    n = len(rows)
    if n == 0:
        print(f"\n### {title}: 无样本")
        return
    base_hit = sum(1 for r in rows if r["base_pred"] == r["actual"])
    new_hit = sum(1 for r in rows if r["new_pred"] == r["actual"])
    fired = [r for r in rows if r["changed"]]
    # 只在改判场上看净收益
    gained = sum(1 for r in fired if r["new_pred"] == r["actual"] and r["base_pred"] != r["actual"])
    lost = sum(1 for r in fired if r["base_pred"] == r["actual"] and r["new_pred"] != r["actual"])
    print(f"\n### {title}  (N={n})")
    print(f"基线命中 {base_hit}/{n} = {base_hit/n*100:.1f}%  →  改判后 {new_hit}/{n} = {new_hit/n*100:.1f}%"
          f"  (净 {(new_hit-base_hit):+d} = {(new_hit-base_hit)/n*100:+.1f}pp)")
    print(f"触发改判 {len(fired)} 场：救回 {gained} / 打飞 {lost} / 净 {gained-lost:+d}")


def main() -> int:
    results = load_results()
    samples = load_samples(results)
    from collections import Counter
    by_season = Counter(s["season"] for s in samples)
    print(f"对齐样本 {len(samples)} 场：" + " ".join(f"{k}={v}" for k, v in sorted(by_season.items())),
          file=sys.stderr)
    if not samples:
        return 1
    predictor = build_predictor()
    rows = collect(samples, predictor)

    print("=" * 62)
    print("德甲「爆冷知识改判门控」离线验证（复刻意甲门控·同 shift）")
    print("=" * 62)

    # 资格漏斗：解释为何触发/不触发（定位绑定约束）
    from collections import Counter
    funnel = Counter(r["reason"] for r in rows)
    print("\n资格漏斗（各阶段拦截原因）：")
    for reason, cnt in funnel.most_common():
        print(f"  {reason:<34}{cnt:>5}")
    # 「预主胜→实非主胜」失手池里，有多少是软主形状 / 满足平客阈值——衡量门控天花板
    home_miss = [r for r in rows if r["base_pred"] == "主胜" and r["actual"] != "主胜"]
    soft_miss = [r for r in home_miss if r["soft_home"]]
    shape_ok = [r for r in home_miss if r["p_d"] >= 0.36 and r["p_a"] >= 0.22 and (r["p_h"] - r["p_d"]) <= 0.025]
    print(f"\n「预主胜→实非主胜」失手 {len(home_miss)} 场中：软主候选 {len(soft_miss)}，"
          f"满足意甲门控概率形状(p_d≥.36/p_a≥.22/差≤.025) 仅 {len(shape_ok)} —— 形状门是主要绑定约束")

    report("池化（25-26 + 26-27）", rows)

    print("\n" + "=" * 62)
    print("【跨赛季时间切分】25-26 训练观察 → 26-27 纯样本外")
    print("=" * 62)
    report("训练观察 · 25-26", [r for r in rows if r["season"] == "2025-26"])
    report("样本外 · 26-27", [r for r in rows if r["season"] == "2026-27"])

    # 触发场明细（便于人工核对是否合理）
    fired = [r for r in rows if r["changed"]]
    print(f"\n触发改判明细（{len(fired)} 场）：")
    for r in fired:
        mark = "✓救回" if (r["new_pred"] == r["actual"] and r["base_pred"] != r["actual"]) else (
            "✗打飞" if (r["base_pred"] == r["actual"] and r["new_pred"] != r["actual"]) else "·中性")
        print(f"  [{r['season']}] {r['match']:<22} 实{r['actual']} 基{r['base_pred']}→改{r['new_pred']} {mark}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
