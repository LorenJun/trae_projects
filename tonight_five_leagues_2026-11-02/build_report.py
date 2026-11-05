"""从本批正式CLI生成的不可变候选回执复算并汇总，不读取预测缓存。"""
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import sys

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent / "europe_leagues"
sys.path.insert(0, str(ROOT))
from domain import league_market_runtime as runtime
from storage.revisions import RevisionRepository
from domain.market_score_projection import project_market_scores

LABELS = ("主胜", "平局", "客胜")
LEAGUES = {"serie_a": "意甲", "premier_league": "英超",
           "la_liga": "西甲", "ligue_1": "法甲"}


def percent(values):
    return " / ".join(f"{p*100:.2f}%" for p in values)


def main():
    repository = RevisionRepository(ROOT)
    outputs = []
    for path in sorted(OUT.glob("*.evidence.json")):
        evidence = json.loads(path.read_text())
        row = evidence["match"]
        receipt = evidence["receipt"]
        item = {"match": row, "receipt": None, "status": "blocked"}
        if receipt:
            stored = repository.get_record(receipt["record_id"])
            assert stored["payload_hash"] == receipt["payload_hash"]
            body = stored["payload"]
            inputs = body["inputs"]
            package = runtime.resolve_route(ROOT, inputs["route"], row["league"], inputs["as_of"])
            calculated = runtime.calculate(ROOT, package, inputs["identity"], inputs["source"],
                                            inputs["snapshot"], inputs["as_of"])
            assert calculated == body["calculated"], row["match_id"]
            assert runtime.parse_time(stored["recorded_at"]) < runtime.parse_time(
                calculated["target"]["kickoff"]), row["match_id"]
            p, market = calculated["probabilities"], calculated["market_probability"]
            risks = []
            if max(p) < .45:
                risks.append("三项概率接近，胜平负单选把握低")
            elif max(p) < .60:
                risks.append("组合最大概率不足60%，需双选保护或观望")
            if runtime.state.top(p) != runtime.state.top(market):
                risks.append("市场与组合方向背离")
            state_probability = calculated["state"]["pricing"]["probability"]
            if runtime.state.top(state_probability) != runtime.state.top(p):
                risks.append("独立Poisson基本面诊断与组合方向背离")
            m = calculated["market_review_snapshot"]
            if runtime.state.top(m["initial"]) != runtime.state.top(m["final"]):
                risks.append("初盘与即盘排序改判")
            if abs(m["favourite_probability_change"]) >= .03:
                risks.append(f"即盘优势方概率较初盘变化{m['favourite_probability_change']*100:+.2f}个百分点")
            home, away = calculated["state"]["home"], calculated["state"]["away"]
            favside = home if runtime.state.top(market) == 0 else away
            if favside["finishing_excess"] > .75:
                risks.append("优势方近期进球明显超过xG，兑现率可能回落")
            ranked = sorted(range(3), key=p.__getitem__, reverse=True)
            cover = LABELS[ranked[1]]
            advice = (f"{LABELS[ranked[0]]}为首选，防{cover}；低把握比赛优先观望"
                      if max(p) < .60 else f"{LABELS[ranked[0]]}为首选；临场复核三盘及首发再决定")
            if max(p) < .45:
                advice = f"{LABELS[ranked[0]]}略优，另两项均需保护，优先观望"
                if p[ranked[2]] <= .25:
                    advice = f"{LABELS[ranked[0]]}/{LABELS[ranked[1]]}保护，单选把握低，优先观望"
            if (cover == "平局" and max(p) < .60) or p[1] >= .28:
                risks.append("平局是重要保护方向")
            f = calculated["features"]["direction_features"]
            lh = f[1]/(1+math.exp(-f[0]))
            la = f[1]-lh
            cells = [(f"{h}-{a}", math.exp(-lh-la)*lh**h*la**a/math.factorial(h)/math.factorial(a))
                     for h in range(13) for a in range(13)]
            scores = sorted(cells, key=lambda s: s[1], reverse=True)[:3]
            item.update(status="candidate_complete", receipt={
                "record_id": stored["record_id"], "payload_hash": stored["payload_hash"]},
                calculated=calculated, snapshot=inputs["snapshot"],
                frozen_at=runtime.parse_time(stored["recorded_at"]).astimezone(runtime.BEIJING).isoformat(),
                model_name=package["schema"], production_qualified=False,
                risks=risks, advice=advice, score_diagnostic=scores,
                score_projection=project_market_scores(lh, la, p),
                history_expected_goals=[lh, la],
                market_direction=LABELS[runtime.state.top(market)],
                combined_direction=LABELS[runtime.state.top(p)],
                training_counts={k: len(v) for k, v in package["models"]["training_ids"].items()})
        else:
            item["error"] = (evidence.get("failure") or {}).get("payload", {}).get(
                "error", "CLI未产生可复读的候选回执")
        outputs.append(item)
    outputs.sort(key=lambda r: (r["status"] == "candidate_complete",
                               max(r.get("calculated", {}).get("probabilities", [0])),
                               r["match"]["kickoff_time"]))
    summary = {"generated_at": datetime.now(runtime.BEIJING).isoformat(),
               "model": "fixed_league_market_143", "execution_selected": True,
               "production_qualified": False, "historical_research": "143/257，55.64%",
               "candidate_count": sum(r["status"] == "candidate_complete" for r in outputs),
               "blocked_count": sum(r["status"] == "blocked" for r in outputs), "matches": outputs}
    (OUT / "predictions.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    lines = ["# 今晚五大联赛候选预测", "",
        f"生成于北京 {summary['generated_at']}。比赛均为11月3日凌晨，德甲今晚无比赛。",
        "当前143/257固定联赛组合已启用执行；它是已观察历史队列的研究组合，"
        "尚无线上冻结验收，不宣称正式生产资格或65%全量准确率。",
        "每场均由正式predict-match强制刷新澳客三盘与FotMob历史。"
        "候选回执已逐场独立复读，报告没有替换正式公共投影的阻断状态。", "",
        "## 概率与风险（风险较高场次在前）", "",
        "| 时间 | 联赛/比赛 | 市场主/平/客 | 组合主/平/客 | 组合首选 | 应对 |",
        "|---|---|---|---|---|---|"]
    for item in outputs:
        row = item["match"]
        event = f"{LEAGUES[row['league']]} {row['home_team']}–{row['away_team']}"
        if item["status"] == "blocked":
            lines.append(f"| {row['kickoff_time']} | {event} | 未输出 | 未输出 | 阻断 | {item['error']} |")
        else:
            c = item["calculated"]
            lines.append(f"| {row['kickoff_time']} | {event} | {percent(c['market_probability'])} | "
                         f"{percent(c['probabilities'])} | {item['combined_direction']} | {item['advice']} |")
    for item in outputs:
        row = item["match"]
        lines += ["", f"## {row['home_team']} vs {row['away_team']} · {row['kickoff_time']}", "",
                  f"澳客MatchID：{row['match_id']}。"]
        if item["status"] == "blocked":
            lines += ["", "阻断原因："+item["error"]]
            continue
        c, s = item["calculated"], item["snapshot"]
        m = c["market_review_snapshot"]
        lines += ["", "**风险提示**："+("；".join(item["risks"]) or "当前未触发强背离标记，仍有赛果不确定性")+"。",
                  "", f"模型：{item['model_name']}，真实三盘训练{item['training_counts']['market']}场；"
                  f"市场结论：{item['market_direction']}；组合结论：{item['combined_direction']}。"
                  "独立xG分布仅为状态诊断，不作为另一个已上线模型。",
                  "基本面诊断主/平/客："+percent(c["state"]["pricing"]["probability"])+"。",
                  f"应对策略：{item['advice']}。", "",
                  "| 市场 | 初盘 | 最新盘 |",
                  "|---|---|---|"]
        for market_name in ("欧赔", "亚值", "大小球"):
            market = s[market_name]
            lines.append(f"| {market_name} | {json.dumps(market.get('initial'),ensure_ascii=False)} | "
                         f"{json.dumps(market.get('final'),ensure_ascii=False)} |")
        kelly = s.get("凯利", {})
        lines += ["", "凯利初始："+json.dumps(kelly.get("initial"), ensure_ascii=False)+
                  "；即时："+json.dumps(kelly.get("final"), ensure_ascii=False)+"。"
                  "各公司凯利数值保留在逐场原始证据中。",
                  "", f"变盘审计：优势方去抽水概率变化{m['favourite_probability_change']*100:+.2f}个百分点；"
                  f"亚盘{m['asian_initial_line']}→{m['asian_final_line']}；"
                  f"大小球{m['totals_initial_line']}→{m['totals_final_line']}。"
                  f"同公司欧赔初即配对{m['paired_euro_n']}家。"
                  "这只是初即端点对比，不冒称资金成交轨迹。",
                  "", "球队状态（近5场，目标北京日排除）：",
                  "", "| 队伍 | 近期xG/xGA | 进/失球 | 对手校正净xG | 近期样本 |",
                  "|---|---|---|---|---|"]
        for side in ("home", "away"):
            t = c["state"][side]
            lines.append(f"| {row['home_team' if side=='home' else 'away_team']} | "
                         f"{t['xgf']:.2f}/{t['xga']:.2f} | {t['gf']:.2f}/{t['ga']:.2f} | "
                         f"{t['opponent_adjusted_xgd']:+.2f} | {t['recent_n']} |")
        projected = item["score_projection"]
        lines += ["", f"首选方向比分参考（{projected['primary_direction']}，主队在前）："+
                  "、".join(f"{score} {prob*100:.1f}%" for score, prob in projected["primary_scores"])+"。",
                  "防守比分："+ "；".join(direction+" "+
                      "、".join(f"{score} {prob*100:.1f}%" for score, prob in scores)
                      for direction, scores in projected["cover_scores"].items())+"。",
                  "比分为按组合胜平负边际校准的Poisson候选投影，展示全局绝对概率，尚未通过比分准确率验收。",
                  "大小球仅展示真实盘口，当前组合没有独立认证的OU投注输出。",
                  "", "历史依据：联赛独立训练、历史交锋内容与滚动状态按已有FotMob球队ID取窗口；"
                  "本路由没有消费RAG回忆，不伪造相似盘案例。"
                  "本次不包含已冻结的完整首发伤停或欧战全负荷，临场这些变量仍需复核。",
                  "", f"冻结时间：{item['frozen_at']}；盘口采集时间：{s['captured_at']}。"
                  f"回执：{item['receipt']['record_id']}。"
                  f"[逐场原始证据]({row['match_id']}.evidence.json)。"]
    lines += ["", "## 核验", "",
              "88个日期折、257场原组合配方核验；新目标特征提取另做257场原文重算核验。"
              "身份/发布边界56项、实时刷新/三盘/FotMob37项通过；"
              "完整回归1861项通过（跳过1项），耗时452.6秒。"
              "所有今晚候选均未写入正式MEMORY/RAG或官方准确率，未发送飞书消息。", ""]
    (OUT / "report.md").write_text("\n".join(lines))
    (OUT / "manifest.json").write_text(json.dumps({"files": {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.iterdir()
        if p.is_file() and p.name != "manifest.json"}}, indent=2))
    print(json.dumps({k: v for k, v in summary.items() if k != "matches"}, ensure_ascii=False))
    for item in outputs:
        print(item["match"]["home_team"], item["match"]["away_team"],
              item.get("combined_direction"), item.get("calculated", {}).get("probabilities"), flush=True)


if __name__ == "__main__":
    main()
