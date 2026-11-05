"""真实前序改判场景的局部门控与固定概率优势保护。"""
import argparse
import copy
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research.research_draw_subtype_features import BASE, LEAGUES
from scripts.research.research_draw_subtype_optimization import metrics
from scripts.research.research_incumbent_residual import save, changes

GATES = {
    "margin_only": {"minimum": 0, "local": False, "no_loss": False},
    "local_net4": {"minimum": 4, "local": True, "no_loss": False},
    "direction_net8": {"minimum": 8, "local": False, "no_loss": False},
    "local_noloss4": {"minimum": 4, "local": True, "no_loss": True},
}
POLICY = {"gates": GATES, "baseline_gap_max": .08, "candidate_draw_margin_min": .02,
          "local_gap_radius": .05, "minimum_gains": 2, "gain_to_false_alarm_ratio": 2,
          "same_league": True, "same_direction": True, "same_day_excluded": True,
          "non_flip_rows": "baseline_probability_unchanged",
          "production_activation": False, "untouched_holdout": False}


def top(p):
    return max(range(3), key=lambda k: p[k])


def profile(r, raw):
    b, c = r["arms"][BASE], r["arms"][raw]
    direction = top(b)
    gap = b[direction]-b[1]
    margin = c[1]-max(c[0], c[2])
    ready = r["usable"] and r["trained"][raw]
    flip = ready and direction != 1 and top(c) == 1
    strong = flip and gap <= .08 and margin >= .02
    return {"direction": direction, "gap": gap, "margin": margin,
            "ready": ready, "flip": flip, "strong": strong}


def decision(target, past, raw, mode):
    current = profile(target, raw)
    if not current["flip"]:
        return False, {"reason": "no_new_draw_flip", "evidence_ids": [], **current}
    if not current["strong"]:
        return False, {"reason": "insufficient_probability_advantage", "evidence_ids": [], **current}
    if mode == "margin_only":
        return True, {"reason": "margin_only_no_historical_validation", "evidence_ids": [], **current}
    spec = GATES[mode]
    evidence = []
    for r in past:
        p = profile(r, raw)
        if (r["date"] < target["date"] and r["league"] == target["league"] and p["strong"]
                and p["direction"] == current["direction"] and
                (not spec["local"] or abs(p["gap"]-current["gap"]) <= .05)):
            evidence.append(r)
    gain = sum(r["label"] == 1 for r in evidence)
    loss = sum(r["label"] == top(r["arms"][BASE]) for r in evidence)
    false = sum(r["label"] != 1 for r in evidence)
    nll_delta = math.fsum(-math.log(r["arms"][raw][r["label"]])+
                         math.log(r["arms"][BASE][r["label"]]) for r in evidence)
    brier_delta = math.fsum(math.fsum(
        (r["arms"][raw][k]-int(r["label"] == k))**2-
        (r["arms"][BASE][k]-int(r["label"] == k))**2 for k in range(3)) for r in evidence)
    checks = {"support": len(evidence) >= spec["minimum"], "gain_support": gain >= 2,
              "net_gain": gain > loss, "false_alarm_ratio": gain >= 2*false,
              "nll": nll_delta <= 0, "brier": brier_delta <= 0}
    if spec["no_loss"]:
        checks["zero_prior_loss"] = loss == 0
    failed = [k for k, v in checks.items() if not v]
    meta = {**current, "reason": "accepted" if not failed else "prior_quality_failed",
            "evidence_ids": [r["id"] for r in evidence], "n": len(evidence),
            "gained": gain, "lost": loss, "false_alarms": false,
            "nll_delta_sum": nll_delta, "brier_delta_sum": brier_delta, "failed_checks": failed}
    return not failed, meta


def scalar_audit(rows, names):
    count = 0
    for pool in [rows, [r for r in rows if r["complete"]],
                 *[[r for r in rows if r["league"] == l] for l in LEAGUES]]:
        for n in names:
            m = [[0]*3 for _ in range(3)]
            for r in pool:
                m[r["label"]][top(r["arms"][n])] += 1
            s = metrics(pool, n)
            assert m == s["confusion"]
            assert sum(m[k][k] for k in range(3)) == s["hits"]
            assert abs(math.fsum(-math.log(r["arms"][n][r["label"]]) for r in pool)/
                       len(pool)-s["nll"]) < 1e-12
            assert abs(math.fsum(math.fsum((r["arms"][n][k]-int(r["label"] == k))**2
                                          for k in range(3)) for r in pool)/
                       len(pool)-s["brier"]) < 1e-12
            count += 1
    return count


def execute(work, verify):
    source = work/"draw_oof_correction_2026-11-01"
    output = work/"draw_local_gate_2026-11-01"
    paths = [source/"predictions.json", source/"verification.json", source/"source_hashes.json",
             work/"draw_local_gate_method_2026-11-01.md", Path(__file__),
             ROOT/"scripts/research/research_draw_subtype_optimization.py"]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    assert json.loads(paths[1].read_text())["status"] == "PASS"
    for path, digest in json.loads(paths[2].read_text()).items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    original = json.loads(paths[0].read_text())
    raws = list(original[0]["trained"])
    assert len(original) == len({r["id"] for r in original}) == 258
    specs = {f"{raw}_{mode}": (raw, mode) for raw in raws for mode in GATES}
    rows, decisions = [], []
    checks = {"target_label_mutations": 0, "prior_relationships": 0,
              "unchanged_non_flip_checks": 0}
    for target in original:
        past = [r for r in original if r["date"] < target["date"] and
                r["league"] == target["league"]]
        arms = {BASE: target["arms"][BASE], **{raw: target["arms"][raw] for raw in raws}}
        metadata = {}
        for name, (raw, mode) in specs.items():
            enabled, meta = decision(target, past, raw, mode)
            arms[name] = target["arms"][raw] if enabled else target["arms"][BASE]
            metadata[name] = meta
            if verify:
                dirty = copy.deepcopy(target)
                dirty.update(label=2, goals=[999, 998])
                assert (enabled, meta) == decision(dirty, past, raw, mode)
                checks["target_label_mutations"] += 1
                if not profile(target, raw)["flip"]:
                    assert arms[name] == target["arms"][BASE]
                    checks["unchanged_non_flip_checks"] += 1
                by_id = {r["id"]: r for r in past}
                for rid in meta["evidence_ids"]:
                    r = by_id[rid]
                    assert r["date"] < target["date"] and r["league"] == target["league"]
                    assert profile(r, raw)["direction"] == meta["direction"]
                    checks["prior_relationships"] += 1
        rows.append({**{k: target[k] for k in ("id", "date", "league", "goals", "label",
                                               "home", "away", "complete")}, "arms": arms})
        decisions.append({"id": target["id"], "date": target["date"],
                          "league": target["league"], "gates": metadata})
    names = list(rows[0]["arms"])
    summary = {"overall": {n: metrics(rows, n) for n in names},
               "complete_256": {n: metrics([r for r in rows if r["complete"]], n) for n in names},
               "by_league": {l: {n: metrics([r for r in rows if r["league"] == l], n) for n in names}
                             for l in LEAGUES},
               "changes": {n: changes(rows, n) for n in names}}
    coverage = {}
    for name, (raw, mode) in specs.items():
        ms = [d["gates"][name] for d in decisions]
        coverage[name] = {"raw_new_draw_flips": sum(m["flip"] for m in ms),
                          "advantage_pass": sum(m["strong"] for m in ms),
                          "enabled": sum(rows[i]["arms"][name] != rows[i]["arms"][BASE]
                                         for i in range(len(rows))),
                          "maximum_prior_support": max(m.get("n", 0) for m in ms),
                          "failed_checks": dict(Counter(
                              k for m in ms for k in m.get("failed_checks", [])))}
    b = summary["overall"][BASE]
    qualified = []
    for name, (_, mode) in specs.items():
        s = summary["overall"][name]
        if (mode != "margin_only" and s["hits"] >= b["hits"] and s["draw_hits"] > b["draw_hits"]
                and s["draw_false_alarms"] <= b["draw_false_alarms"] and
                s["nll"] <= b["nll"] and s["brier"] <= b["brier"]):
            qualified.append(name)
    summary["qualified_research_candidates"] = qualified
    lines = ["# 改判场景局部门控试验（2026-11-01）", "",
             "本轮复用已验证的真实前序OOF修正，固定4类门控×4组模型。"
             "门控只作用于新增主/客胜→平局改判，其余比赛保留原概率，"
             "避免对所有比赛统一修正。研究队列此前已多轮观察，不自动上线。",
             "", "实际结果：仅概率优势过滤的总平局修正为149/258、平局命中8、误报9；"
             "它比未门控148/258、误报11略好，但仍差于153/258、误报3的基准。"
             "历史门控全部启用0场，前序同类支持最多1场，无法满足至少4/8场要求。"
             "仅过滤1:1修正拒绝全部2场新改判，恢复基准，没有新增命中。",
             "", "## 对照与门控结果", "",
             "| 方案 | 命中/258 | 平局命中/误报 | 1:1命中 | NLL | Brier | 实际启用 |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for n in names:
        s = summary["overall"][n]
        lines.append(f'| {n} | {s["hits"]} | {s["draw_hits"]}/{s["draw_false_alarms"]} | '
                     f'{s["one_one_hits"]} | {s["nll"]:.6f} | {s["brier"]:.6f} | '
                     f'{coverage[n]["enabled"] if n in coverage else "—"} |')
    lines += ["", "## 门控支持度", "",
              "| 方案 | 原始新增改平 | 概率优势通过 | 最大前序同类样本 |",
              "|---|---:|---:|---:|"]
    for n, c in coverage.items():
        lines.append(f'| {n} | {c["raw_new_draw_flips"]} | {c["advantage_pass"]} | '
                     f'{c["maximum_prior_support"]} |')
    lines += ["", "margin_only仅根据赛前概率优势过滤，不具备历史收益验证；"
              "即便该对照改善也不能视为合格上线门。"
              "历史门另要求前序同联赛、同原方向改判的新增命中超过原命中损失、"
              "新增命中至少为误报两倍、NLL/Brier不差，局部零损失门还要求历史原命中损失0场。",
              "", "## 原始修正的可挽回范围", ""]
    for raw in raws:
        ch = summary["changes"][raw]
        lines.append(f'- {raw}：原始可新增命中{len(ch["gained_ids"])}场，'
                     f'原命中损失{len(ch["lost_ids"])}场。门控仅从原始改判中筛选，'
                     "不能创造原始模型从未提出的新平局命中。")
    lines += ["", "## 结论", "",
              f'满足本批准确率、平局命中、误报和NLL/Brier研究条件的历史门控候选：'
              + ("、".join(qualified) if qualified else "无")+"。",
              "未启用只说明缺少可重复证据，不能表述为平局修复成功。"
              "预测未发生改判的场次保持原概率；固定概率优势过滤的收益代价及完整256场子集"
              "均保留在summary.json。逐场门控原因、前序证据ID见decisions.json。",
              "当前不修改生产模型。", ""]
    text = "\n".join(lines)
    if verify:
        assert hashes == json.loads((output/"source_hashes.json").read_text())
        assert json.loads(json.dumps(POLICY)) == json.loads((output/"policy.json").read_text())
        for path, value in [("predictions.json", rows), ("decisions.json", decisions),
                            ("summary.json", summary), ("coverage.json", coverage)]:
            assert value == json.loads((output/path).read_text())
        assert text == (output/"report.md").read_text()
        checks["independent_metric_groups"] = scalar_audit(rows, names)
        save(output/"verification.json", {"status": "PASS", **checks})
    else:
        assert output.parent.is_dir()
        if output.exists():
            assert output.is_dir() and {p.name for p in output.iterdir()} <= {
                "source_hashes.json", "policy.json", "predictions.json", "decisions.json",
                "summary.json", "coverage.json", "report.md", "verification.json"}
        else:
            output.mkdir()
        for path, value in [("source_hashes.json", hashes), ("policy.json", POLICY),
                            ("predictions.json", rows), ("decisions.json", decisions),
                            ("summary.json", summary), ("coverage.json", coverage)]:
            save(output/path, value)
        (output/"report.md").write_text(text)
    print(json.dumps({"qualified": qualified, "coverage": coverage,
                      "overall": {n: (s["hits"], s["draw_hits"], s["draw_false_alarms"])
                                  for n, s in summary["overall"].items()},
                      "verify": verify}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    execute(args.work.resolve(), args.verify)
