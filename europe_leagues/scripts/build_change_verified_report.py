"""将完整独立风险证据汇总进研究记录；不训练模型或自动认定目标完成。"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import select

ROOT = Path(__file__).resolve().parents[1]
MARKER = "## 扩展候选完整核验汇总（自动证据汇总）"


def load(path):
    return json.loads(path.read_text())


def render(workspace, risk_path):
    risk = load(risk_path)
    assert risk["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    assert risk["full_target_denominator"] == 258
    assert risk["goal_achieved"] is False and risk["production_activation"] is False
    for name, digest in risk["source_hashes"].items():
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == digest, name
    text = [MARKER, "", "全部方案使用同一个258场真实三盘评估队列。"
            "这是已多次查看的历史研究，不是未接触留出集或线上赛前冻结验收。",
            "", "| 轮次 | 固定方案 | 命中/258 | 准确率 | NLL | Brier | ECE10 | 较第94轮新增/丢失 |",
            "|---|---|---:|---:|---:|---:|---:|---:|"]
    best = (153, "第94轮 advantage_ridge3", None)
    for number, detail in risk["rounds"].items():
        verification = workspace/f"change_direction_round{number}_verification_2026-10-31.json"
        metrics = workspace/f"change_direction_round{number}_metrics_2026-10-31.json"
        assert load(verification)["status"] == load(metrics)["status"] == "PASS"
        assert detail["independent_fold_coverage"]["all_target_ids_exactly_once"] == 258
        summary = load(workspace/f"change_direction_round{number}_2026-10-31/summary.json")
        measured = detail["overall"]["all"]
        assert set(measured) == set(summary["overall"])
        for name, m in measured.items():
            assert m["samples"] == 258
            assert all(m[k] == v for k, v in summary["overall"][name].items())
            text.append(f"| {number} | {name} | {m['hits']} | {m['accuracy']:.4f}% | "
                        f"{m['nll']:.6f} | {m['brier']:.6f} | {m['ece10_descriptive']:.6f} | "
                        f"{m['gain_vs_round94']}/{m['loss_vs_round94']} |")
            if m["hits"] > best[0]:
                best = (m["hits"], f"第{number}轮 {name}", m)
        text += ["", f"第{number}轮全部模型重拟合与独立分组指标PASS；"
                 f"折覆盖为{detail['independent_fold_coverage']['target_folds']}个当前目标折、"
                 "258个目标恰好各一次。"]
        for name, m in measured.items():
            if name in ("market", "round22_best", "round94_best"):
                continue
            interval = detail["whole_day_bootstrap_descriptive"][name]
            ci = interval["accuracy_percentile95_percent"]
            delta = interval["accuracy_delta_vs_round94_percentile95_points"]
            text.append(f"{name}：整日bootstrap准确率95%描述区间"
                        f"{ci[0]:.4f}%–{ci[1]:.4f}%，相对第94轮差值"
                        f"{delta[0]:+.4f}至{delta[1]:+.4f}个百分点；"
                        f"配对精确p={m['paired_exact_p_descriptive']:.6f}。")
    hits, name, m = best
    text += ["", f"本次汇总及既有已核验候选的最高Top1为{name}，"
             f"{hits}/258（{100*hits/258:.4f}%）。超过65%的数值门槛为168/258，"
             f"当前差额{max(0, 168-hits)}场。数值门槛与完整目标验收分开，"
             "本汇总不自动认定目标完成、不激活生产模型。"]
    if m is not None:
        text.append(f"最高Top1方案NLL={m['nll']:.6f}、Brier={m['brier']:.6f}、"
                    f"ECE10={m['ece10_descriptive']:.6f}；"
                    "最高值来自多轮已查看队列的探索，不能当作无选择偏差的泛化证据。")
    pool = risk["single_selection_pool"]
    if pool:
        text.append(f"七候选利用目标赛果后的单选覆盖上界为"
                    f"{pool['single_selection_upper_bound_hits']}/258；"
                    "这是诊断上界，不能用于训练目标选择或计作实际命中率。")
    text += ["整日bootstrap、Wilson、配对检验均为描述；"
             "Holm仅覆盖本次列出的比较，不修正所有此前轮次选择偏差。",
             f"[完整独立风险证据](computer://{risk_path})", ""]
    return "\n".join(text), best


def execute(workspace, risk_path, report, wait_pid, preview):
    if wait_pid:
        queue = select.kqueue()
        try:
            event = select.kevent(wait_pid, filter=select.KQ_FILTER_PROC,
                                  flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                                  fflags=select.KQ_NOTE_EXIT)
            try:
                events = queue.control([event], 1, None)
                if events and events[0].flags & select.KQ_EV_ERROR:
                    assert events[0].data == 3
            except ProcessLookupError:
                pass
        finally:
            queue.close()
    text, best = render(workspace, risk_path)
    if preview:
        print(text)
        return
    old = report.read_text()
    assert MARKER not in old, "report_section_already_present"
    hits, name, m = best
    lines = old.splitlines()
    heading = lines.index("## 当前阶段结果")
    assert lines[heading+2].startswith("固定258场")
    lines[heading+2] = (f"固定258场真实三盘队列，当前完整核验最高Top1为{name}："
                        f"{hits}/258（{100*hits/258:.4f}%）。超过65%至少需要168场，"
                        f"当前尚差{max(0,168-hits)}场。"
                        "最新全部固定方案、概率质量、得失与风险见文末完整核验汇总；"
                        "本记录不自动认定目标完成或激活生产模型。")
    report.write_text("\n".join(lines)+"\n\n"+text)
    print("REPORT_UPDATED", str(report), datetime.now(timezone.utc).isoformat(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--risk", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--wait-pid", type=int)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.risk.resolve(), args.report.resolve(),
            args.wait_pid, args.preview)
