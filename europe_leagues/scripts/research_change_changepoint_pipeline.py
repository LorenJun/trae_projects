"""等待前置核验，再顺序完成结构模型与证据汇总；不自动上线。"""
import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import select
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save


def execute(workspace, wait_pid):
    pipeline = workspace/"change_direction_round101_102_pipeline_2026-10-31.json"
    assert not pipeline.exists()
    state = {"status": "RUNNING", "full_target_denominator": 258,
             "goal_achieved": False, "production_activation": False, "steps": []}
    def write():
        state["updated_at"] = datetime.now(timezone.utc).isoformat()
        save(pipeline, state)
    write()
    if wait_pid:
        state["steps"].append({"name": "round101_full_verification", "status": "WAITING",
                               "wait_pid": wait_pid})
        write()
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
    try:
        for suffix in ("verification", "metrics", "input_audit"):
            assert load(workspace/f"change_direction_round101_{suffix}_2026-10-31.json")["status"] == "PASS"
        assert load(workspace/"change_direction_round101_day_risk_audit_2026-10-31.json")["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
        if state["steps"]:
            state["steps"][-1]["status"] = "PASS"
        write()
        env = {**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
               "VECLIB_MAXIMUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        source = workspace/"change_direction_round102_2026-10-31"
        calls = [
            ("round102_train", ["research_change_symmetric_changepoint.py", "--output", str(source)]),
            ("round102_verify", ["research_change_symmetric_changepoint.py", "--output", str(source),
                "--verify", "--receipt", str(workspace/"change_direction_round102_verification_2026-10-31.json")]),
            ("round102_metrics", ["verify_change_probability_metrics.py", "--source", str(source),
                "--receipt", str(workspace/"change_direction_round102_metrics_2026-10-31.json")]),
            ("round102_day_risk", ["diagnose_change_expanded_results.py", "--rounds", "102",
                "--output", str(workspace/"change_direction_round102_day_risk_audit_2026-10-31.json")]),
        ]
        for name, args in calls:
            state["steps"].append({"name": name, "status": "RUNNING"})
            write()
            print("START", name, flush=True)
            subprocess.run([sys.executable, "-B", str(ROOT/"scripts"/args[0]), *args[1:]],
                           cwd=ROOT, env=env, check=True)
            state["steps"][-1]["status"] = "PASS"
            write()
        report = workspace/"change_direction_research_2026-10-31.md"
        text = ["## 第101、102轮完整核验结果", "",
                "两轮均完整258场，全部模型、概率、整日风险PASS；未按结果拼接联赛赢家。",
                "这是反复查看的历史研究，仍不是未接触留出集或线上赛前冻结验收。", "",
                "| 轮次/固定方案 | 命中/258 | NLL | Brier | ECE10 | 较第94轮新增/丢失 |",
                "|---|---:|---:|---:|---:|---:|"]
        best = 153
        for number in (101, 102):
            if number == 102:
                text += ["", "| 轮次/固定方案 | 命中/258 | NLL | Brier | ECE10 | 较第94轮新增/丢失 |",
                         "|---|---:|---:|---:|---:|---:|"]
            riskpath = workspace/f"change_direction_round{number}_day_risk_audit_2026-10-31.json"
            risk = load(riskpath)
            assert risk["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
            for p, digest in risk["source_hashes"].items():
                assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
            detail = risk["rounds"][str(number)]
            for name, m in detail["overall"]["all"].items():
                if name in ("market", "round22_best", "round94_best") or name.startswith("round101_"):
                    continue
                assert m["samples"] == 258
                best = max(best, m["hits"])
                text.append(f"| {number}/{name} | {m['hits']} | {m['nll']:.6f} | {m['brier']:.6f} | "
                            f"{m['ece10_descriptive']:.6f} | {m['gain_vs_round94']}/{m['loss_vs_round94']} |")
            v = load(workspace/f"change_direction_round{number}_verification_2026-10-31.json")
            coverage = detail["independent_fold_coverage"]
            assert coverage["all_target_ids_exactly_once"] == 258 and v["status"] == "PASS"
            text += ["", f"第{number}轮核验计数：`{v}`。",
                     f"独立折覆盖：`{coverage}`。"]
            for name in (("joint_cp_offset_round94_25",) if number == 101 else ("symmetric_cp_round94_25",)):
                interval = detail["whole_day_bootstrap_descriptive"][name]
                ci = interval["accuracy_delta_vs_round94_percentile95_points"]
                text.append(f"{name}：31个北京日10000次整块bootstrap相对第94轮准确率差"
                            f"95%描述区间{ci[0]:+.4f}至{ci[1]:+.4f}个百分点，未校正所有轮次选择偏差。")
            text.append(f"[第{number}轮完整风险证据](computer://{riskpath})")
        audit = load(workspace/"change_direction_round101_input_audit_2026-10-31.json")
        assert audit["status"] == "PASS"
        text += ["", f"第101轮独立枚举{audit['independent_feature_rows']}特征行、"
                 f"{audit['independent_team_history_windows']}球队窗口、{audit['dependency_leaves']}更早依赖；"
                 "258个原始快照复读真实三盘PASS。首轮元组/JSON列表比较失败，统一列表后重新全量训练，"
                 "初次与修正后的特征/预测/折/指标/政策全部一致，未改变模型数学或结果。首轮产物保留明确未验收状态。",
                 f"当前完整核验最高{best}/258（{100*best/258:.4f}%），"
                 f"超过65%至少168，差额{max(0,168-best)}。仍需新样本验证，不自动激活生产。",
                 "[第101轮原始输入与修正审计](computer://"
                 f"{workspace/'change_direction_round101_input_audit_2026-10-31.json'})", ""]
        old = report.read_text()
        assert text[0] not in old
        marker = "# 五联赛数据变化模型研究记录\n"
        assert old.startswith(marker)
        report.write_text(marker+"\n"+"\n".join(text)+"\n"+old[len(marker):])
        state["status"] = "COMPLETE_RESEARCH_ONLY"
        state["best_verified_hits"] = best
        write()
        print("PIPELINE_PASS", best, "/258", flush=True)
    except Exception as error:
        state["status"] = "FAILED"
        state["error_type"] = type(error).__name__
        write()
        raise


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace", type=Path, default=ROOT.parent)
    p.add_argument("--wait-pid", type=int)
    a = p.parse_args()
    execute(a.workspace.resolve(), a.wait_pid)
