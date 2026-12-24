"""Tests for the answer cache: when it helps, and when it must stay out of the way."""

import httpx
import psycopg
import pytest

from fakes import FakeStore
from sentinel.cache import cache_key, may_save
from test_gateway import QUESTION, FakeInternet, ask, failure


def complete(text="Hello!", **changes):
    """An answer that is finished, so it may be saved."""
    choice = {"finish_reason": "stop", "message": {"role": "assistant", "content": text}, **changes}
    return httpx.Response(200, json={
        "choices": [choice], "usage": {"prompt_tokens": 5, "completion_tokens": 2}})


def test_second_time_comes_from_the_cache_for_free():
    internet, store = FakeInternet(groq=complete("Saved!")), FakeStore(cache_minutes=60)
    response = ask(internet, times=2, store=store)
    assert internet.called == ["groq"]  # the AI was asked only once
    assert response.json()["choices"][0]["message"]["content"] == "Saved!"
    assert response.headers["x-sentinel-cache"] == "hit"
    assert response.headers["x-sentinel-cost-usd"] == "0.00000000"
    first, second = store.calls
    assert (second.outcome, second.cost_usd, second.saved_usd) == ("cache_hit", 0, first.cost_usd)


def test_cache_is_off_unless_the_app_switched_it_on():
    internet, store = FakeInternet(groq=complete()), FakeStore()
    assert ask(internet, times=2, store=store).headers["x-sentinel-cache"] == "off"
    assert internet.called == ["groq", "groq"] and store.answers == {}


def test_saved_answers_still_work_when_the_budget_is_spent():
    internet = FakeInternet(groq=complete())
    store = FakeStore(cache_minutes=60, budget="0.000001")
    assert ask(internet, times=2, store=store).status_code == 200
    assert ask(internet, {**QUESTION, "temperature": 0}, store=store).status_code == 429


def test_requests_with_tools_are_never_cached():
    internet, store = FakeInternet(groq=complete()), FakeStore(cache_minutes=60)
    ask(internet, {**QUESTION, "tools": [{"type": "function"}]}, times=2, store=store)
    assert internet.called == ["groq", "groq"] and store.answers == {}


@pytest.mark.parametrize("reply", [
    complete(finish_reason="length"),                       # cut off half way
    complete(text=None),                                    # empty
    complete(message={"content": "x", "tool_calls": [1]}),  # wants to use a tool
    failure(400, "bad"),
])
def test_incomplete_answers_are_not_saved(reply):
    store = FakeStore(cache_minutes=60)
    ask(FakeInternet(groq=reply), store=store)
    assert store.answers == {}


def test_strange_answers_are_not_saved():
    for body in ({}, {"choices": []}, {"choices": "x"}, {"choices": [None]}, {"choices": [{}]}):
        assert not may_save(200, body)


def test_broken_cache_does_not_stop_answers():
    store = FakeStore(cache_minutes=60, cache_error=psycopg.OperationalError("down"))
    response = ask(FakeInternet(groq=complete()), store=store)
    assert response.status_code == 200
    assert response.headers["x-sentinel-cache"] == "miss"


def test_what_counts_as_the_same_question():
    base = cache_key(1, {"model": "fast", "messages": ["a"]}, ["m1"])
    assert cache_key(1, {"messages": ["a"], "model": "fast", "stream": False}, ["m1"]) == base
    different = [
        cache_key(2, {"model": "fast", "messages": ["a"]}, ["m1"]),   # another app
        cache_key(1, {"model": "smart", "messages": ["a"]}, ["m1"]),  # another model name
        cache_key(1, {"model": "fast", "messages": ["b"]}, ["m1"]),   # another question
        cache_key(1, {"model": "fast", "messages": ["a"]}, ["m2"]),   # routing table changed
        cache_key(1, {"model": "fast", "messages": ["a"], "temperature": 0}, ["m1"]),
    ]
    assert len({base, *different}) == 6
