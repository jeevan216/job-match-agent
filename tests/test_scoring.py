import pytest

from app.scoring import score_match

FACTS = {"p1", "s1"}


def req(status, importance="must", fact_id="p1"):
    return {"name": "Python", "importance": importance, "status": status, "fact_id": fact_id}


def test_all_met():
    assert score_match([req("met"), req("met", "nice")], [], [], FACTS) == {
        "score": 100, "verdict": "apply"}


def test_all_missing():
    assert score_match([req("missing", fact_id=None)], [], [], FACTS) == {
        "score": 0, "verdict": "skip"}


def test_partial_match():
    # Must met 2, must partial 1, nice missing 0: 3 of 5 points = 60.
    items = [req("met"), req("partial"), req("missing", "nice", None)]
    assert score_match(items, [], [], FACTS) == {"score": 60, "verdict": "apply"}


def test_just_under_the_limit_is_skip():
    # Must met 2, must missing 0: 2 of 4 points = 50.
    items = [req("met"), req("missing", fact_id=None)]
    assert score_match(items, [], [], FACTS) == {"score": 50, "verdict": "skip"}


def test_unknown_fact_id():
    with pytest.raises(ValueError, match="Unknown fact_id 'made_up'"):
        score_match([req("met", fact_id="made_up")], [], [], FACTS)


def test_empty_list():
    with pytest.raises(ValueError, match="at least one"):
        score_match([], [], [], FACTS)


def test_blocker_beats_a_high_score():
    assert score_match([req("met")], ["2026 graduates only"], [], FACTS) == {
        "score": 100, "verdict": "skip"}


def test_scam_sign_beats_a_high_score():
    assert score_match([req("met")], [], ["Pay a fee."], FACTS) == {
        "score": 100, "verdict": "check_first"}
