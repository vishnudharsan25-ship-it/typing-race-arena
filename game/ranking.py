def rank_key(result):
    """Official ordering: completed first, mistakes, time, accuracy, then WPM."""
    completed = bool(result.get("completed"))
    return (
        0 if completed else 1,
        int(result.get("mistake_count", result.get("mistakes", 0)) or 0),
        int(result.get("completion_ms") or 2**63 - 1),
        -float(result.get("accuracy", 0) or 0),
        -float(result.get("wpm", 0) or 0),
        str(result.get("name", "")).casefold(),
    )


def rank_results(results):
    return sorted(results, key=rank_key)
