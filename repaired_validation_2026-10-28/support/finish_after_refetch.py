"""Continue this one validation batch on a process-exit event, without polling."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import traceback

HERE = Path(__file__).resolve().parents[1]
WORKSPACE = HERE.parent
ROOT = WORKSPACE / "europe_leagues"
ORIGINAL = WORKSPACE / "latest_code_accuracy_2026-10-28/inputs/audited_inputs.json.gz"
LEAGUE_CN = {
    "premier_league": "英超", "la_liga": "西甲", "serie_a": "意甲",
    "bundesliga": "德甲", "ligue_1": "法甲",
}


def state(status, **fields):
    payload = {"updated_at": datetime.now().isoformat(), "status": status, **fields}
    temporary = HERE / "followup_status.tmp"
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    temporary.replace(HERE / "followup_status.json")
    print(json.dumps(payload, ensure_ascii=False), flush=True)


def report_tail(text):
    path = HERE / "report.md"
    original = path.read_text()
    prefix = original.split("## 全量进度", 1)[0]
    path.write_text(prefix + "## 全量进度\n\n" + text + "\n")


def execute(arguments, log_name):
    with (HERE / log_name).open("x") as log:
        subprocess.run([sys.executable, "-B", *map(str, arguments)],
                       cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)


def wait_for_exit(pid):
    if hasattr(select, "kqueue"):
        queue = select.kqueue()
        try:
            event = select.kevent(pid, filter=select.KQ_FILTER_PROC,
                                  flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                                  fflags=select.KQ_NOTE_EXIT)
            try:
                queue.control([event], 0, 0)
            except ProcessLookupError:
                return
            queue.control(None, 1, None)
        finally:
            queue.close()
    else:
        try:
            fd = os.pidfd_open(pid)
        except ProcessLookupError:
            return
        try:
            select.select([fd], [], [])
        finally:
            os.close(fd)


def can_retry_incomplete(manifest):
    if manifest.get("stop_reason") or not manifest.get("original_sources_unchanged"):
        return False
    unfinished = [r for r in manifest["matches"] if r["status"] != "complete"]
    if not unfinished or any(r["status"] not in ("partial", "fetch_failed") for r in unfinished):
        return False
    evidence = json.dumps(unfinished, ensure_ascii=False).casefold()
    return not any(marker in evidence for marker in (
        "verification", "captcha", "验证", "熔断", "circuit", '"blocked": true',
    ))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--refetch-pid", type=int, required=True)
    args = parser.parse_args()
    state("awaiting_refetch_exit", refetch_pid=args.refetch_pid)
    wait_for_exit(args.refetch_pid)
    manifest = json.loads((HERE / "refetch/fetch_manifest.json").read_text())
    if manifest["target_count"] == 393 and can_retry_incomplete(manifest):
        state("retrying_incomplete_once", counts=manifest["counts"], retry_limit=1)
        execute([
            ROOT / "scripts/refetch_accuracy_cohort.py",
            "--inputs", ORIGINAL,
            "--seed-manifest", WORKSPACE / "refreshed_accuracy_2026-10-28/fetch_manifest.json",
            "--output", HERE / "refetch", "--timeout", "180",
        ], "refetch_retry_execution.log")
        manifest = json.loads((HERE / "refetch/fetch_manifest.json").read_text())
    counts = manifest["counts"]
    if (counts != {"complete": 393} or manifest["target_count"] != 393
            or not manifest["original_sources_unchanged"]):
        blocked = [r for r in manifest["matches"] if r["status"] != "complete"]
        state("refetch_incomplete", counts=counts, stop_reason=manifest.get("stop_reason"),
              first_unfinished=[{
                  "match_id": r["record"]["match_id"],
                  "external_match_id": r["record"]["external_match_id"],
                  "status": r["status"], "error": r.get("error"),
              } for r in blocked[:5]])
        report_tail(
            f"截至 {manifest['updated_at']}，补抓状态为 `{json.dumps(counts, ensure_ascii=False)}`。\n\n"
            f"停止原因：`{manifest.get('stop_reason') or '抓取已退出但队列未完整'}`。"
            "全量复算未执行，未用旧盘口补位，未发布为最新完整统计。\n\n"
            "详见 [补抓清单](refetch/fetch_manifest.json)、[后续执行状态](followup_status.json)。\n\n"
            "此前 97 场固定输入验证结果仍是偏样本研究，不能外推为整体效果。"
        )
        return
    state("building_full_inputs", counts=counts)
    new_inputs = HERE / "full_inputs.json.gz"
    execute([
        ROOT / "scripts/build_refetched_accuracy_inputs.py",
        "--original-inputs", ORIGINAL,
        "--fetch-manifest", HERE / "refetch/fetch_manifest.json",
        "--output", new_inputs,
    ], "full_inputs_execution.log")
    state("replaying_formal_cli", counts=counts)
    execute([
        ROOT / "app/cli.py", "replay-latest-accuracy",
        "--inputs", new_inputs, "--output", HERE / "full_cli",
    ], "full_cli_execution.log")
    state("independent_full_audit", counts=counts)
    execute([
        HERE / "support/audit_replay.py",
        "--replay", HERE / "full_cli", "--inputs", new_inputs,
        "--prior", WORKSPACE / "refreshed_accuracy_2026-10-28/partial_cli",
        "--output", HERE / "full_independent_audit.json", "--require-full",
    ], "full_audit_execution.log")
    audit = json.loads((HERE / "full_independent_audit.json").read_text())
    metric = audit["metrics"]
    lines = [
        f"393/393 场补抓三盘完整；393 场经正式 CLI 逐日隔离复算和独立审计，"
        f"阻断 {audit['blocked_n']} 场。",
        "",
        f"实际平局 {metric['actual_draws']} 场；最终选平 {metric['draw_picks']} 场，"
        f"命中 {metric['draw_hits']} 场，召回 {metric['draw_recall']:.2%}。",
        f"胜平负命中 {metric['single_direction_hits']}/393"
        f"（{metric['single_direction_accuracy']:.2%}）；"
        f"NLL {metric['nll']:.6f}，Brier {metric['brier']:.6f}。",
        "",
        "| 联赛 | 样本 | 胜平负命中 | 实际平局 | 选平/命中 | 平局召回 | 平局精确率 | NLL | Brier |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for league, m in audit["by_league"].items():
        precision = f"{m['draw_precision']:.2%}" if m["draw_precision"] is not None else "无选平"
        recall = f"{m['draw_recall']:.2%}" if m["draw_recall"] is not None else "无实际平局"
        lines.append(
            f"| {LEAGUE_CN[league]} | {m['n']} | {m['single_direction_hits']} | "
            f"{m['actual_draws']} | {m['draw_picks']}/{m['draw_hits']} | {recall} | "
            f"{precision} | {m['nll']:.6f} | {m['brier']:.6f} |")
    pairs = audit["same_raw_prior_pairs"]
    lines += [
        "",
        f"与修复前严格同盘口指纹可配对 {pairs['n']} 场。"
        f"其平局命中为 {pairs['before']['draw_hits']}→{pairs['after']['draw_hits']}；"
        "其余比赛增加了重抓输入，不能把全量指标变化当作五项修复的因果收益。",
        "",
        "已核对输入、原始盘口与执行源码指纹；比赛日及同日数据严格隔离；"
        "最终决策与核心输出一致，没有生产写回。",
        f"最终决策不同于概率首选的合法观察记录数："
        f"{len(audit['accepted_decision_differs_from_argmax'])}。详见逐场审计。",
        "",
        "此次结果仅属于 `postmatch_refetch_research`。赛后盘口与历史重建不能证明"
        "本版本实战收益，也不能进入生产训练。最新准确率指针未替换。",
        "",
        "[全量正式指标](full_cli/metrics.json) · "
        "[独立审计](full_independent_audit.json) · "
        "[执行状态](followup_status.json)",
    ]
    report_tail("\n".join(lines))
    state("completed_research_validation", counts=counts, metrics=metric,
          prospective_gain_certified=False, latest_pointer_updated=False)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        state("followup_failed", error=str(exc), traceback=traceback.format_exc())
        report_tail(
            f"后续复算或审计失败：`{exc}`。未发布为完整最新统计。\n\n"
            "详见 [执行状态](followup_status.json) 及对应执行日志。"
        )
        raise
