from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from tracker.llm import AIError, Gemini, LimitReached, Number


class Shape(BaseModel):
    answer: int


class Busy(Exception):
    def __init__(self, code, text=""):
        super().__init__(text)
        self.code = code


def reply(text):
    meta = SimpleNamespace(
        prompt_token_count=10, candidates_token_count=2, thoughts_token_count=None
    )
    return SimpleNamespace(text=text, usage_metadata=meta)


def make(tmp_path, *steps, waits=None):
    steps = list(steps)

    def generate_content(**_):
        step = steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return reply(step)

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    sleep = (waits if waits is not None else []).append
    return Gemini(cache=tmp_path, client=client, sleep=sleep, per_minute=10)


def test_an_answer_is_saved_and_not_asked_for_twice(tmp_path):
    ai = make(tmp_path, '{"answer": 4}')
    assert ai.ask("r", "c", Shape) == ai.ask("r", "c", Shape) == Shape(answer=4)


def test_it_waits_for_its_turn(tmp_path):
    waits = []
    ai = make(tmp_path, '{"answer": 1}', '{"answer": 2}', waits=waits)
    ai.ask("r", "one", Shape)
    ai.ask("r", "two", Shape)
    assert waits[0] == 0
    assert 5.5 < waits[1] <= 6


def test_a_busy_model_and_a_broken_answer_are_tried_again(tmp_path):
    ai = make(tmp_path, Busy(503), "not json", '{"answer": 5}')
    assert ai.ask("r", "c", Shape).answer == 5


def test_two_broken_answers_stop(tmp_path):
    with pytest.raises(AIError, match="wrong shape"):
        make(tmp_path, "no", "no").ask("r", "c", Shape)


def test_the_daily_limit_and_a_bad_key_are_told_apart(tmp_path):
    with pytest.raises(LimitReached):
        make(tmp_path, Busy(429, "RequestsPerDay")).ask("r", "c", Shape)
    with pytest.raises(AIError, match="refused"):
        make(tmp_path, Busy(400, "bad key")).ask("r", "c", Shape)


def test_numbers_written_in_odd_ways_do_not_stop_the_run():
    class Row(BaseModel):
        low: Number = None

    for text, number in (("1,100", 1100), ("11.7%", "11.7"), ("−5.4", "-5.4"), (3, 3)):
        assert Row(low=text).low == Decimal(number)
    for text in ("N/A", "", "10 to 12", None):
        assert Row(low=text).low is None
