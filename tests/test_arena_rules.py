from game.ranking import rank_results
from game.scoring import accuracy, apply_typing_result, wpm
from game.tournament import split_groups
from game.typing_engine import is_correct


def _result(name, *, completed=True, mistakes=0, time_ms=1000, accuracy_value=100, wpm_value=60):
    return {
        "name": name, "completed": completed, "mistake_count": mistakes,
        "completion_ms": time_ms, "accuracy": accuracy_value, "wpm": wpm_value,
    }


def test_ranking_prioritizes_mistakes_before_time_and_points():
    ordered = rank_results([
        _result("Fast-but-sloppy", mistakes=7, time_ms=1000),
        _result("Fast-four", mistakes=4, time_ms=900),
        _result("Clean-slowest", mistakes=2, time_ms=9999),
        _result("Fast-four-second", mistakes=4, time_ms=1200),
    ])
    assert [item["name"] for item in ordered] == ["Clean-slowest", "Fast-four", "Fast-four-second", "Fast-but-sloppy"]


def test_accuracy_and_wpm_tiebreakers_and_incomplete_order():
    ordered = rank_results([
        _result("Incomplete", completed=False, mistakes=0, time_ms=None),
        _result("Lower accuracy", mistakes=2, time_ms=1000, accuracy_value=90, wpm_value=90),
        _result("Higher accuracy", mistakes=2, time_ms=1000, accuracy_value=98, wpm_value=5),
        _result("Higher WPM", mistakes=2, time_ms=1000, accuracy_value=98, wpm_value=80),
    ])
    assert [item["name"] for item in ordered] == ["Higher WPM", "Higher accuracy", "Lower accuracy", "Incomplete"]


def test_typing_attempts_are_single_commits_and_mistakes_permanent():
    class Score:
        correct_count = mistake_count = wrong_typed_count = score = penalty_points = streak = 0

    score = Score()
    apply_typing_result(score, True)
    apply_typing_result(score, False)
    assert (score.correct_count, score.mistake_count, score.score) == (1, 1, 5)
    assert score.penalty_points == 5
    assert is_correct("apex", "apex")
    assert not is_correct("apx", "apex")


def test_accuracy_wpm_and_grouping():
    assert accuracy(4, 5) == 80.0
    assert wpm(10, 60_000) == 10.0
    groups = split_groups(list(range(11)), 5)
    assert [len(group) for group in groups] == [4, 4, 3]
    assert all(groups)


def test_solo_practice_allows_single_player():
    # Practice races may run with one registered player (allow_singletons).
    assert split_groups(["only"], 5, allow_singletons=True) == [["only"]]
    assert split_groups(["only"], 1, allow_singletons=True) == [["only"]]
    # Non-practice grouping still requires at least two players.
    try:
        split_groups(["only"], 5)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for a single non-practice player")


def test_practice_grouping_allows_a_single_player():
    assert split_groups(["Solo"], 1, allow_singletons=True) == [["Solo"]]
    assert split_groups(["A", "B", "C"], 1, allow_singletons=True) == [["A"], ["B"], ["C"]]
