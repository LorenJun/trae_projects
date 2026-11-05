"""以真实summary生成阶段研究图，不把反复选择当泛化证据。"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scripts.research_change_three_seasons import load, save


def plot(root, output):
    assert output.parent.is_dir()
    rounds = [61, 63, 64, 65, 66]
    labels = ["Three seasons", "Splines / trees", "Uniform window",
              "Ordinal margin", "Recovered history"]
    rows = []
    for number, label in zip(rounds, labels):
        path = root/f"change_direction_round{number}_2026-10-31"/"summary.json"
        summary = load(path)
        candidates = {k: v for k, v in summary["overall"].items()
                      if k not in ("market", "round22_best")}
        name, best = max(candidates.items(), key=lambda item: item[1]["hits"])
        assert best["samples"] == 258
        rows.append({"round": number, "label": label, "candidate": name,
                     "source": str(path), **best})
    reference = load(root/"change_direction_round61_2026-10-31/summary.json")["overall"]
    fig, axes = plt.subplots(1, 2, figsize=(13, 5), gridspec_kw={"width_ratios": [1.15, 1]})
    colors = ["#527baf"]*len(rows)
    bars = axes[0].barh(labels[::-1], [r["hits"] for r in rows][::-1], color=colors)
    axes[0].axvline(168, color="#b34a43", ls="--", lw=1.6, label="Above 65%: 168 / 258")
    axes[0].axvline(151, color="#408060", lw=1.5, label="Existing best: 151 / 258")
    axes[0].axvline(139, color="#717171", ls=":", lw=1.5, label="Market: 139 / 258")
    axes[0].set_xlim(110, 178)
    for bar, r in zip(bars, rows[::-1]):
        axes[0].text(bar.get_width()+.6, bar.get_y()+bar.get_height()/2,
                     f'{r["hits"]} ({r["accuracy"]:.2f}%)', va="center", fontsize=9)
    axes[0].set_xlabel("Correct Top1 predictions on the same 258 matches")
    axes[0].set_title("New candidates: full-cohort comparison")
    handles, legend_labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, legend_labels, loc="lower left", bbox_to_anchor=(.075, .065),
               fontsize=9, frameon=False)
    existing = reference["round22_best"]["confusion_actual_rows"]
    actual = [sum(row) for row in existing]
    correct = [existing[k][k] for k in range(3)]
    x = range(3)
    axes[1].bar(x, correct, label="Correct", color="#408060")
    axes[1].bar(x, [n-c for n, c in zip(actual, correct)], bottom=correct,
                label="Missed", color="#ba7470")
    for i, (n, c) in enumerate(zip(actual, correct)):
        axes[1].text(i, n+2, f"{c} / {n} correct", ha="center", fontsize=10)
    axes[1].set_xticks(list(x), ["Home win", "Draw", "Away win"])
    axes[1].set_ylim(0, 135)
    axes[1].set_ylabel("Actual outcome counts")
    axes[1].set_title("Existing best: where the 107 misses remain")
    axes[1].legend(frameon=False, loc="upper right")
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Data-change research: 65% target remains unmet", fontsize=15)
    fig.text(.5, .025,
        "Postmatch-refetched research; strict past-day training; repeatedly inspected cohort; no production activation.",
        ha="center", fontsize=9, color="#555555")
    fig.tight_layout(rect=[0, .2, 1, .94])
    fig.savefig(output.with_suffix(".png"), dpi=160)
    fig.savefig(output.with_suffix(".svg"))
    save(output.with_suffix(".json"), {"denominator": 258,
        "target_required_correct": 168, "existing_best_hits": 151, "market_hits": 139,
        "previously_inspected_cohort": True, "new_candidates": rows})
    plt.close(fig)
    print(output.with_suffix(".png"), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    plot(Path(a.root).resolve(), Path(a.output).resolve())
