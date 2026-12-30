def apply_typing_result(score, correct, *, correct_points=10, incorrect_penalty=5):
    if correct:
        score.correct_count += 1
        score.streak += 1
        score.score += correct_points
        if score.streak % 5 == 0:
            score.score += 10
        return 0
    score.mistake_count += 1
    score.wrong_typed_count += 1
    score.streak = 0
    score.penalty_points += incorrect_penalty
    score.score -= incorrect_penalty
    return incorrect_penalty


def accuracy(correct, total):
    return round(100.0 * correct / total, 2) if total else 0.0


def wpm(correct, elapsed_ms):
    return round(correct * 60000.0 / max(int(elapsed_ms or 0), 1), 2)
