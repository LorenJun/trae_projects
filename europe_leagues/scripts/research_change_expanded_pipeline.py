"""一次性串接扩展OOF复核及两轮研究；等待已有进程退出，不重复训练。"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text())


def stamp():
    return datetime.now(timezone.utc).isoformat()


def execute(workspace, wait_pid):
    assert workspace.is_dir() and ROOT.parent == workspace
    receipt = workspace/"change_direction_expanded_pipeline_2026-10-31.json"
    report = workspace/"change_direction_expanded_pipeline_2026-10-31.md"
    assert not receipt.exists() and not report.exists()
    state = {"status": "RUNNING", "started_at": stamp(), "waiting_for_pid": wait_pid,
             "steps": [], "goal_achieved": False, "production_activation": False,
             "full_target_denominator": 258,
             "recipe_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}

    def write_state():
        state["updated_at"] = stamp()
        receipt.write_text(json.dumps(state, ensure_ascii=False, indent=2)+"\n")

    write_state()
    python = workspace/".venv/bin/python3"
    env = {**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
           "VECLIB_MAXIMUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    common = ["--source", str(workspace/"change_direction_recovered_history_2026-10-31"),
              "--priced", str(workspace/"change_direction_round39_2026-10-31"),
              "--incumbent", str(workspace/"change_direction_round22_2026-10-31")]
    r95 = workspace/"change_direction_round95_2026-10-31"
    v95 = workspace/"change_direction_round95_verification_2026-10-31.json"
    rounds = {n: workspace/f"change_direction_round{n}_2026-10-31" for n in (95, 96, 97)}

    def run(name, arguments):
        entry = {"step": name, "status": "RUNNING", "started_at": stamp()}
        state["steps"].append(entry)
        write_state()
        print(name, "started", flush=True)
        # Child output stays in a temporary, automatically removed file.
        with tempfile.TemporaryFile(mode="w+") as log:
            result = subprocess.run([str(python), "-B", *arguments], cwd=ROOT,
                                    env=env, stdout=log, stderr=subprocess.STDOUT)
            log.seek(0)
            tail = log.read()[-6000:]
        if result.returncode:
            entry.update(status="FAILED", returncode=result.returncode, error_tail=tail)
            write_state()
            raise RuntimeError(name+" failed:\n"+tail)
        entry.update(status="PASS", completed_at=stamp())
        write_state()
        print(name, "PASS", tail[-900:], flush=True)

    try:
        if wait_pid:
            print("Waiting for existing training process", wait_pid, flush=True)
            # macOS kernel exit notification: no sleep loop or repeated status queries.
            queue = select.kqueue()
            try:
                event = select.kevent(wait_pid, filter=select.KQ_FILTER_PROC,
                                      flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                                      fflags=select.KQ_NOTE_EXIT)
                try:
                    notifications = queue.control([event], 1, None)
                    if notifications and notifications[0].flags & select.KQ_EV_ERROR:
                        assert notifications[0].data == 3, notifications
                except ProcessLookupError:
                    pass
            finally:
                queue.close()
        for name in ("oof.json", "predictions.json", "folds.json", "summary.json"):
            assert (r95/name).is_file(), "existing_training_incomplete:"+name
        assert len(read(r95/"oof.json")) == 1433
        assert len(read(r95/"predictions.json")) == 258
        native_args = common+[
            "--spectral", str(workspace/"change_direction_round92_2026-10-31"),
            "--spectral-receipt", str(workspace/"change_direction_round92_verification_2026-10-31.json"),
            "--output", str(r95), "--receipt", str(v95)]
        run("round95_full_verification", ["scripts/verify_change_expanded_native_oof.py", *native_args])
        assert read(v95)["status"] == "PASS"
        run("round95_independent_metrics", ["scripts/verify_change_probability_metrics.py",
            "--source", str(r95), "--receipt",
            str(workspace/"change_direction_round95_metrics_2026-10-31.json")])
        meta = common+["--oof", str(r95), "--oof-receipt", str(v95),
                       "--output", str(rounds[96])]
        run("round96_training", ["scripts/research_change_expanded_oof_error.py", *meta])
        run("round96_full_verification", ["scripts/research_change_expanded_oof_error.py",
            *meta, "--verify", "--receipt",
            str(workspace/"change_direction_round96_verification_2026-10-31.json")])
        run("round96_independent_metrics", ["scripts/verify_change_probability_metrics.py",
            "--source", str(rounds[96]), "--receipt",
            str(workspace/"change_direction_round96_metrics_2026-10-31.json")])
        gain = common+[
            "--baseline", str(workspace/"change_direction_round94_2026-10-31"),
            "--baseline-receipt", str(workspace/"change_direction_round94_verification_2026-10-31.json"),
            "--oof", str(r95), "--oof-receipt", str(v95), "--output", str(rounds[97])]
        run("round97_training", ["scripts/research_change_expanded_advantage_gate.py", *gain])
        run("round97_full_verification", ["scripts/research_change_expanded_advantage_gate.py",
            *gain, "--verify", "--receipt",
            str(workspace/"change_direction_round97_verification_2026-10-31.json")])
        run("round97_independent_metrics", ["scripts/verify_change_probability_metrics.py",
            "--source", str(rounds[97]), "--receipt",
            str(workspace/"change_direction_round97_metrics_2026-10-31.json")])
        for n in rounds:
            for path, digest in read(rounds[n]/"source_hashes.json").items():
                assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
        text = ["# 扩展真实OOF研究结果", "",
                "三轮全部保留258场目标；1433条历史OOF、1279条六候选共同合格历史。",
                "本报告来自多次查看过的历史研究队列，不是未接触留出或线上赛前冻结验收。", "",
                "| 轮次 | 固定方案 | 命中/258 | 准确率 | NLL | Brier |",
                "|---|---|---:|---:|---:|---:|"]
        result = {}
        for n, path in rounds.items():
            summary = read(path/"summary.json")
            result[str(n)] = summary["overall"]
            for name, m in summary["overall"].items():
                text.append(f"| {n} | {name} | {m['hits']} | {m['accuracy']:.4f}% | "
                            f"{m['nll']:.6f} | {m['brier']:.6f} |")
        text += ["", "全部输入散列末次复读保持一致。完整复核与独立分组指标均PASS。",
                 "目标是否达成仍须针对实际最佳方案做完整证据审计，本流水线不自动标记目标完成或激活生产。"]
        report.write_text("\n".join(text)+"\n")
        state.update(status="PASS_research_pipeline_not_goal_completion",
                     completed_at=stamp(), results=result, report=str(report))
        write_state()
        print(state["status"], str(report), flush=True)
    except Exception as error:
        state.update(status="FAILED", failed_at=stamp(), error=str(error))
        write_state()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=lambda v: Path(v).resolve(), default=ROOT.parent)
    parser.add_argument("--wait-pid", type=int)
    args = parser.parse_args()
    execute(args.workspace, args.wait_pid)
