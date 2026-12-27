from decimal import Decimal

from evaluation.promises.score import Claim, score, total


def claim(verdict="kept", low="11", high=None, metric="ebitda_margin", due="FY26"):
    return Claim(
        call="acme/q1",
        metric=metric,
        due=due,
        low=low and Decimal(low),
        high=high and Decimal(high),
        verdict=verdict,
    )


def test_a_right_answer():
    s = score([claim()], [claim()])
    assert (s.promises, s.found, s.right, s.extra, s.wrongly_missed) == (1, 1, 1, 0, 0)


def test_a_wrong_number_is_not_a_find():
    s = score([claim(low="11")], [claim(low="15", verdict="missed")])
    assert (s.found, s.extra, s.wrongly_missed) == (0, 1, 1)


def test_a_wrong_missed_is_counted():
    s = score([claim("kept")], [claim("missed")])
    assert (s.found, s.right, s.wrongly_missed) == (1, 0, 1)


def test_not_deciding_is_not_the_same_as_accusing():
    s = score([claim("missed")], [claim("cant_tell")])
    assert (s.undecided, s.wrongly_missed, s.missed_caught) == (1, 0, 0)


def test_one_open_end_still_matches_but_opposite_ends_do_not():
    assert score([claim(low="15", high="17")], [claim(low="15")]).found == 1
    assert score([claim(low="15")], [claim(low=None, high="20")]).found == 0


def test_each_claim_is_used_once_and_scores_add_up():
    one = score([claim(), claim()], [claim()])
    assert one.found == 1
    assert total([one, one]).promises == 4
