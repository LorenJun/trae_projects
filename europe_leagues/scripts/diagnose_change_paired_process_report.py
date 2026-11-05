"""第117轮过程诊断报告，只消费完整PASS回执。"""
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load


def render(workspace, diagnostic_path):
    d = load(diagnostic_path)
    assert d["status"] == "PASS_POSTMATCH_PAIRED_PROCESS_DIAGNOSTIC_ONLY"
    assert d["current_season_raw_matches"] == 404 and d["scored_matches"] == 365
    assert len(d["exclusions"]) == 39
    for p, digest in d["source_hashes"].items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
    directory = workspace/"change_direction_round117_2026-10-31"
    v = load(workspace/"change_direction_round117_verification_2026-10-31.json")
    assert v["status"] == "PASS" and v["full_target_denominator"] == 258
    assert v["complete_refits"] == v["all_fold_target_pollution"] == 264
    assert v["feature_future_pollution"] == v["monthly_weight_future_pollution"] == 88
    summary = load(directory/"summary.json")["overall"]
    names = [name+suffix for name in load(directory/"policy.json")["specs"]
             for suffix in ("", "_market25", "_round94_25")]
    best = max(names, key=lambda name: summary[name]["hits"])
    hits = summary[best]["hits"]
    assert summary["round94_best"]["hits"] == 153
    required = {"independent_means": 5840, "independent_scalar_errors": 5840,
                "independent_relative_error_coordinates": 4380,
                "independent_scalar_arm_points": 360,
                "independent_scalar_difference_points": 180,
                "independent_scalar_first_draw": 180,
                "independent_scalar_interval_bounds": 360}
    assert all(d["checks"][k] == value for k, value in required.items())
    lines = ["# 第117轮配对损失：实际过程误差复核", "",
             f"完整258场三盘最高新增`{best}`命中{hits}/258，既有最佳153/258。"
             f"本轮与既有最佳中的最高距168场门槛仍差{max(0,168-max(153,hits))}场。"
             "历史探索不自动证明完整目标验收或未来泛化。",
             "",
             "过程诊断保持404场原始比赛、365场冻结native与39场冷启动。"
             "365场不替代258场三盘Top1，残差单位不能解释为实际进球强度或胜平负概率。"
             "负的MSE差表示117误差降低。",
             "",
             "| 坐标与过程 | 116 MSE | 117 MSE | 117减116整日95%差值区间 |",
             "|---|---:|---:|---:|"]
    for kind, label in (("attack_difference", "主减客进攻差"),
                        ("reverse_defense_difference", "客减主防守差"),
                        ("paired_advantage", "合成优势")):
        value = d["summary"][kind]["all"]
        for c, process in enumerate(("进球", "npxG")):
            old = value["scores"]["frozen116_split"]["squared_error"][c]
            new = value["scores"]["frozen117_paired"]["squared_error"][c]
            low, high = value["descriptive_95pct_interval"]["squared_error"][c]
            lines.append(f"| {label}：{process} | {old:.6f} | {new:.6f} | "
                         f"[{low:+.6f}, {high:+.6f}] |")
    overall = d["summary"]["paired_advantage"]["all"]
    crosses = [low <= 0 <= high for low, high in
               overall["descriptive_95pct_interval"]["squared_error"]]
    lines += ["", f"合成优势进球/npxG差值区间是否跨零：{crosses[0]}/{crosses[1]}。"
              "跨零不能宣称稳定提升；未跨零仍只是未校正历次选择的历史描述。",
              "",
              "| 联赛 | 场数 | 进球优势MSE：116→117 | npxG优势MSE：116→117 |",
              "|---|---:|---:|---:|"]
    mapping = {"bundesliga": "德甲", "la_liga": "西甲", "ligue_1": "法甲",
               "premier_league": "英超", "serie_a": "意甲"}
    assert set(d["summary"]["paired_advantage"]) == {"all", *mapping}
    total = 0
    for league, label in mapping.items():
        value = d["summary"]["paired_advantage"][league]
        total += value["matches"]
        old = value["scores"]["frozen116_split"]["squared_error"]
        new = value["scores"]["frozen117_paired"]["squared_error"]
        lines.append(f"| {label} | {value['matches']} | {old[0]:.6f}→{new[0]:.6f} | "
                     f"{old[1]:.6f}→{new[1]:.6f} |")
    assert total == 365
    lines += ["", f"{overall['whole_days']}个北京日，10000次整日配对bootstrap，seed=117。"
              "共享日期抽样保留同日及比赛内关联，不发明预测方差或密度。",
              "核验5840冻结均值、5840标量误差、4380相对坐标、360方案点估计、"
              "180配对差值点、180首抽标量及360区间端点；"
              f"{len(d['source_hashes'])}项来源散列复读一致。",
              f"[逐场回执](computer://{diagnostic_path})；"
              f"[完整研究记录](computer://{workspace/'change_direction_research_2026-10-31.md'})。",
              "未激活生产，未以筛样、事后联赛拼接或区间上端宣称达标。", ""]
    return "\n".join(lines)
