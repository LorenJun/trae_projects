"""全队列赛后诊断比分似然、低总进球及平局混合质量，不回灌模型。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import logsumexp
from scipy.stats import poisson, skellam
from sklearn.metrics import roc_auc_score
from scripts.research_change_three_seasons import load, save
from scripts.research_change_diagonal_score_mixture import SPECS


def diagnose(source, priced, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    for path, digest in load(source/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    rows = load(source/"predictions.json")
    prices = {r["id"]: r for r in load(priced/"features.json")}
    assert len(rows) == 258 and len({r["id"] for r in rows}) == 258
    assert all(all(r[k] == prices[r["id"]][k] for k in ("date", "league", "goals", "label"))
               for r in rows)
    goals = np.array([r["goals"] for r in rows])
    totals = goals.sum(axis=1)
    is_draw = goals[:, 0] == goals[:, 1]
    low = totals <= 2
    result = {}
    for name in ("market_independent_scores", *SPECS):
        if name == "market_independent_scores":
            rates = np.array([prices[r["id"]]["priced_features"][:2] for r in rows])
            eta = np.zeros(len(rows))
            diagonal_rate = np.sqrt(rates.prod(axis=1))
        else:
            evidence = [r["joint_score_mixture_evidence"][name] for r in rows]
            rates = np.array([[e["home_rate"], e["away_rate"]] for e in evidence])
            eta = np.array([e["diagonal_weight"] for e in evidence])
            diagonal_rate = np.array([e["diagonal_rate"] for e in evidence])
        independent_logp = poisson.logpmf(goals, rates).sum(axis=1)
        diagonal_logp = np.where(is_draw, poisson.logpmf(goals[:, 0], diagonal_rate), -np.inf)
        mixture_logp = logsumexp(np.array([np.log1p(-eta)+independent_logp,
            np.log(np.maximum(eta, 1e-300))+diagonal_logp]), axis=0)
        count_logp = logsumexp(np.array([
            np.log1p(-eta)+poisson.logpmf(totals, rates.sum(axis=1)),
            np.log(np.maximum(eta, 1e-300))+np.where(
                totals % 2 == 0, poisson.logpmf(totals//2, diagonal_rate), -np.inf)]), axis=0)
        independent_p = np.array([skellam.sf(0, rates[:, 0], rates[:, 1]),
            skellam.pmf(0, rates[:, 0], rates[:, 1]),
            skellam.cdf(-1, rates[:, 0], rates[:, 1])]).T
        probabilities = (1-eta[:, None])*independent_p
        probabilities[:, 1] += eta
        low_probability = (1-eta)*poisson.cdf(2, rates.sum(axis=1))+eta*poisson.cdf(1, diagonal_rate)
        labels = np.array([r["label"] for r in rows])
        result[name] = {
            "score_nll": float(-np.mean(mixture_logp)),
            "corrected_rates_without_mixture_score_nll": float(-np.mean(independent_logp)),
            "score_nll_actual_draw": float(-np.mean(mixture_logp[is_draw])),
            "score_nll_actual_nondraw": float(-np.mean(mixture_logp[~is_draw])),
            "total_count_nll": float(-np.mean(count_logp)),
            "low_count_brier": float(np.mean((low_probability-low)**2)),
            "mean_low_count_probability": float(np.mean(low_probability)),
            "mean_diagonal_weight": float(eta.mean()),
            "min_diagonal_weight": float(eta.min()), "max_diagonal_weight": float(eta.max()),
            "mean_diagonal_weight_actual_draw": float(eta[is_draw].mean()),
            "mean_diagonal_weight_actual_nondraw": float(eta[~is_draw].mean()),
            "draw_probability_auc": float(roc_auc_score(is_draw, probabilities[:, 1])),
            "draw_top1_count": int(sum(probabilities.argmax(axis=1) == 1)),
            "corrected_rates_without_mixture_hits": int(sum(independent_p.argmax(axis=1) == labels)),
            "mixture_hits": int(sum(probabilities.argmax(axis=1) == labels))}
        if name != "market_independent_scores":
            np.testing.assert_allclose(probabilities, [r["arms"][name] for r in rows],
                                       atol=1e-12, rtol=0)
    save(receipt, {"status": "PASS_POSTMATCH_DIAGNOSTIC_ONLY", "full_market_denominator": 258,
        "actual_draws": int(is_draw.sum()), "actual_low_count_rate": float(low.mean()),
        "target_goals_used_only_for_diagnosis": True, "no_training_feedback": True,
        "production_activation": False, "results": result, "source_hashes": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (
                source/"predictions.json", priced/"features.json", Path(__file__))}})
    print(result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "priced", "receipt"):
        parser.add_argument("--"+name, required=True)
    args = parser.parse_args()
    diagnose(*[Path(v).resolve() for v in (args.source, args.priced, args.receipt)])
