"""Write-once pre-registration and evaluator for selective (abstaining) 1X2 prediction.

The registration is frozen once: its sha256 is stored in a lock file and every
evaluation refuses to run if either file changed. Only LIVE_FROZEN ledger rows
(frozen strictly before kickoff, frozen after registration) count as evidence.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import stat

REGISTRATION = {
    "id": "selective_complete_chain_q40_v1",
    "registered_at": "2026-11-02",
    "experiment_class": "LIVE_FROZEN",
    "hypothesis": "完整链max概率不低于前序40%分位的比赛，出手准确率高于完整链全量参考55.43%，目标65%",
    "confidence": "max(complete_chain probability)",
    "threshold": {"quantile": 0.4, "pool": "all_leagues", "strictly_earlier_beijing_date": True,
                  "min_prior_rows": 30},
    "baseline_pool": "r0_market_prior_2026-11-02/predictions.json (258场历史已观察，只作门槛前序池，不计入成绩)",
    "primary_metrics": ["acted_accuracy", "acted_log_loss"],
    "secondary_metrics": ["coverage", "abstained_shadow_accuracy", "r0_acted_log_loss"],
    "success": {"min_acted": 150, "acted_accuracy_wilson_lower_gt": 0.5543,
                "acted_accuracy_target": 0.65, "acted_log_loss_not_worse_than_r0": True},
    "checkpoints_acted": [50, 100, 150],
    "stop_rules": {"futility": "检查点处出手准确率Wilson 95%上界 < 0.65 时停止并记为未达标",
                   "coverage_floor": "检查点处覆盖率 < 0.30 时停止并复核门槛漂移",
                   "no_parameter_change": "期间不得修改门槛、置信度或模型；改动需新编号重新注册"},
    "shadow_scoring": "被放弃场次照常记录完整链与R0预测并赛后计分，不得删除",
    "historical_note": "258场探查（出手145命中95，65.5%）已观察，仅作立项依据，不计入验收",
    "excluded": ["赛后采集的首发/伤停/盘口", "收盘价作为赛前特征", "未通过真实三盘质量门的比赛"],
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def register(out):
    out.mkdir(parents=True, exist_ok=True)
    reg, lock = out/"registration.json", out/"registration.lock"
    if reg.exists() or lock.exists():
        raise SystemExit(f"already registered, refusing to overwrite: {reg}")
    reg.write_text(json.dumps(REGISTRATION, ensure_ascii=False, indent=2, sort_keys=True)+"\n")
    lock.write_text(sha(reg)+"\n")
    for p in (reg, lock):
        os.chmod(p, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    print("REGISTERED", sha(reg))


def load_registration(out):
    reg, lock = out/"registration.json", out/"registration.lock"
    if sha(reg) != lock.read_text().strip():
        raise SystemExit("registration hash mismatch: file was modified after freezing")
    return json.loads(reg.read_text())


def wilson(k, n, z=1.959963984540054):
    if not n:
        return (0.0, 1.0)
    p = k/n
    c = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    m = (p+z*z/(2*n))/(1+z*z/n)
    return (m-c, m+c)


def quantile(values, q):
    v = sorted(values)
    pos = (len(v)-1)*q
    lo = math.floor(pos)
    return v[lo]+(v[min(lo+1, len(v)-1)]-v[lo])*(pos-lo)


def argmax(p):
    return max(range(3), key=p.__getitem__)


def evaluate(reg, history, ledger):
    """history: [{date, complete_chain}] already-observed pool; ledger: live frozen rows."""
    t = reg["threshold"]
    valid, invalid = [], []
    for r in ledger:
        ok = (r.get("frozen_at") and r.get("kickoff") and r["frozen_at"] < r["kickoff"]
              and r["frozen_at"][:10] >= reg["registered_at"] and r.get("market_gate_passed"))
        (valid if ok else invalid).append(r)
    pool = [{"date": h["date"], "c": max(h["complete_chain"])} for h in history]
    pool += [{"date": r["date"], "c": max(r["complete_chain"])} for r in valid]
    decided = []
    for r in sorted(valid, key=lambda r: (r["date"], r["id"])):
        prior = [p["c"] for p in pool if p["date"] < r["date"]]
        if len(prior) < t["min_prior_rows"]:
            invalid.append(dict(r, reason="insufficient_prior"))
            continue
        cut = quantile(prior, t["quantile"])
        decided.append(dict(r, cut=cut, act=max(r["complete_chain"]) >= cut))
    scored = [r for r in decided if r.get("label") in (0, 1, 2)]
    acted = [r for r in scored if r["act"]]
    shadow = [r for r in scored if not r["act"]]
    hits = sum(argmax(r["complete_chain"]) == r["label"] for r in acted)
    ll = (lambda rows, k: sum(-math.log(max(r[k][r["label"]], 1e-15)) for r in rows)/len(rows)
          if rows else None)
    lo, hi = wilson(hits, len(acted))
    s = reg["success"]
    report = {"registration_id": reg["id"], "valid": len(valid), "invalid": len(invalid),
              "decided": len(decided), "scored": len(scored), "acted": len(acted), "hits": hits,
              "acted_accuracy": hits/len(acted) if acted else None, "wilson95": [lo, hi],
              "coverage": len(acted)/len(scored) if scored else None,
              "acted_log_loss": ll(acted, "complete_chain"), "r0_acted_log_loss": ll(acted, "r0"),
              "abstained": len(shadow),
              "abstained_shadow_accuracy": (sum(argmax(r["complete_chain"]) == r["label"]
                                             for r in shadow)/len(shadow) if shadow else None)}
    reached = [c for c in reg["checkpoints_acted"] if len(acted) >= c]
    if not reached:
        report["verdict"] = "COLLECTING"
    elif hi < s["acted_accuracy_target"]:
        report["verdict"] = "STOP_FUTILITY"
    elif report["coverage"] < 0.30:
        report["verdict"] = "STOP_COVERAGE"
    elif len(acted) >= s["min_acted"]:
        ll_ok = report["acted_log_loss"] <= report["r0_acted_log_loss"]
        report["verdict"] = ("PASS" if lo > s["acted_accuracy_wilson_lower_gt"] and ll_ok else "FAIL")
    else:
        report["verdict"] = f"CHECKPOINT_{reached[-1]}_CONTINUE"
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("register", "evaluate"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--history", type=Path)
    p.add_argument("--ledger", type=Path)
    a = p.parse_args()
    if a.command == "register":
        return register(a.out)
    reg = load_registration(a.out)
    history = json.loads(a.history.read_text())
    ledger = ([json.loads(x) for x in a.ledger.read_text().splitlines() if x.strip()]
              if a.ledger and a.ledger.exists() else [])
    print(json.dumps(evaluate(reg, history, ledger), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
