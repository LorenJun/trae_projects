"""Read-only parsing of completed MEMORY entries for CLI review reports."""
import re
from domain.totals_settlement import settle_totals, totals_pick


def parse_winner_from_score(score_text):
    match = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", str(score_text or ""))
    if not match:
        return None
    home_score, away_score = int(match.group(1)), int(match.group(2))
    return "主胜" if home_score > away_score else "客胜" if home_score < away_score else "平局"


def split_predicted_scores(raw_text):
    raw = str(raw_text or "").strip()
    if not raw:
        return []
    parts = re.split(r"\s*>\s*|\s*/\s*", raw)
    return [re.sub(r"\s+", "", item) for item in parts if item.strip()]


def parse_over_under_pick(raw_text):
    raw = str(raw_text or "").strip()
    if not raw:
        return None
    match = re.search(r"([大小])球?\s*([0-9.]+)", raw)
    if not match:
        return None
    if any(word in raw for word in ("中性", "观望", "不出手", "未出手", "neutral")):
        return None
    try:
        return totals_pick({"side": match.group(1), "line": float(match.group(2))})
    except ValueError:
        return None


def extract_prediction_memory_completed_entries(memory_text):
    start_marker = "<!-- prediction-memory:start -->"
    end_marker = "<!-- prediction-memory:end -->"
    start_index = memory_text.find(start_marker)
    end_index = memory_text.find(end_marker)
    if start_index == -1 or end_index == -1 or end_index <= start_index:
        return []
    block = memory_text[start_index:end_index]
    in_completed = False
    entries, current = [], []
    for line in block.splitlines():
        stripped = line.strip()
        if stripped == "#### 已完赛":
            in_completed = True
            current = []
            continue
        if not in_completed:
            continue
        if stripped.startswith("#### ") and stripped != "#### 已完赛":
            break
        if line.startswith("- ["):
            if current:
                entries.append("\n".join(current).rstrip())
            current = [line]
            continue
        if current:
            current.append(line)
    if current:
        entries.append("\n".join(current).rstrip())
    return [item for item in entries if item.strip()]


def parse_memory_completed_entry(entry_text):
    lines = [line.rstrip() for line in entry_text.splitlines() if line.strip()]
    if not lines:
        return None
    headline = lines[0].strip()
    pred_line = next((line.strip() for line in lines if "预测:" in line), "")
    result_line = next((line.strip() for line in lines if "赛果:" in line), headline)
    meta_line = next((line.strip() for line in lines if "记忆ID:" in line), "")
    memory_key_match = re.match(r"- \[(?P<key>[^\]]+)\]", headline)
    memory_key = memory_key_match.group("key").strip() if memory_key_match else ""
    memory_id_match = re.search(r"记忆ID:\s*(.+?)(?:\s*\|\s*更新时间:|$)", meta_line)
    memory_id = memory_id_match.group(1).strip() if memory_id_match else ""
    after_bracket = headline.split("] ", 1)[1] if "] " in headline else headline.lstrip("- ").strip()
    headline_tokens = after_bracket.split()
    match_date = headline_tokens[0] if headline_tokens and re.match(r"\d{4}-\d{2}-\d{2}", headline_tokens[0]) else ""
    if " vs " in after_bracket:
        left, right = after_bracket.split(" vs ", 1)
        away_team = re.split(r"\s+\|", right, maxsplit=1)[0].strip()
        left_tokens = left.split()
        home_team = " ".join(left_tokens[2:]).strip() if len(left_tokens) >= 3 else left.strip()
    else:
        home_team = away_team = ""
    predicted_winner_match = re.search(r"预测:\s*(主胜|客胜|平局)", pred_line)
    predicted_winner = predicted_winner_match.group(1) if predicted_winner_match else None
    confidence_match = re.search(r"预测:\s*(?:主胜|客胜|平局)\s*\(([\d.]+)%\)", pred_line)
    confidence_pct = float(confidence_match.group(1)) if confidence_match else None
    score_match = re.search(r"比分:\s*([^|；]+)", pred_line)
    predicted_scores = split_predicted_scores(score_match.group(1) if score_match else "")
    ou_match = re.search(r"大小球:\s*([^|；]+)", pred_line)
    predicted_ou = parse_over_under_pick(ou_match.group(1) if ou_match else "")
    actual_result_match = re.search(r"赛果:\s*(主胜|客胜|平局)\s+(\d+\s*-\s*\d+)", result_line)
    actual_winner, actual_score = None, ""
    if actual_result_match:
        actual_winner = actual_result_match.group(1)
        actual_score = re.sub(r"\s+", "", actual_result_match.group(2))
    if not actual_winner and actual_score:
        actual_winner = parse_winner_from_score(actual_score)
    win_hit = bool(predicted_winner and actual_winner and predicted_winner == actual_winner)
    score_hit = bool(actual_score and predicted_scores and actual_score in predicted_scores)
    ou_status = "缺失"
    ou_win_stake = ou_loss_stake = ou_push_stake = 0.0
    if predicted_ou and actual_score:
        home_score, away_score = [int(item) for item in actual_score.split("-")]
        total_goals = home_score + away_score
        settlement = settle_totals(total_goals, predicted_ou["line"], predicted_ou["side"])
        units = settlement["units"]
        ou_win_stake, ou_loss_stake = max(units, 0), max(-units, 0)
        ou_push_stake = 1 - ou_win_stake - ou_loss_stake
        ou_status = {"win": "命中", "loss": "未中", "half_win": "半赢",
                     "half_loss": "半输", "push": "走水"}[settlement["label"]]
    return {
        "headline": headline, "memory_key": memory_key, "memory_id": memory_id,
        "match_id": memory_id or memory_key,
        "league": memory_key.split("|", 1)[0].strip() if "|" in memory_key else "",
        "match_date": match_date, "home_team": home_team, "away_team": away_team,
        "predicted_winner": predicted_winner, "confidence_pct": confidence_pct,
        "predicted_scores": predicted_scores,
        "predicted_scores_display": " / ".join(predicted_scores) if predicted_scores else "缺失",
        "predicted_ou": predicted_ou,
        "predicted_ou_display": ou_match.group(1).strip() if ou_match else "缺失",
        "actual_winner": actual_winner, "actual_score": actual_score,
        "win_hit": win_hit, "score_hit": score_hit, "ou_status": ou_status,
        "ou_win_stake": ou_win_stake, "ou_loss_stake": ou_loss_stake,
        "ou_push_stake": ou_push_stake,
    }
