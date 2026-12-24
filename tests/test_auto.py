"""Tests for "auto": choosing the cheap or the strong model."""

import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from fakes import APP_KEY, FakeStore
from sentinel.classify import classify
from sentinel.costs import Price
from sentinel.main import create_app
from test_gateway import GEMINI, GROQ, SETTINGS, FakeInternet, failure, ok

EASY, HARD = "What is an API?", "Compare two databases for our shop."
OLD = date(2020, 1, 1)
AUTO = replace(
    SETTINGS,
    routes={"fast": [GROQ], "smart": [GEMINI]},
    auto={"easy": "fast", "hard": "smart"},
    prices={GROQ.name: [Price(OLD, Decimal(1), Decimal(2))],
            GEMINI.name: [Price(OLD, Decimal(3), Decimal(4))]},
)


def ask(internet, question, settings=AUTO, store=None, model="auto", headers=None):
    app = create_app(settings, store or FakeStore(), httpx.MockTransport(internet))
    with TestClient(app) as client:
        return client.post(
            "/v1/chat/completions", headers={"Authorization": f"Bearer {APP_KEY}", **(headers or {})},
            json={"model": model, "messages": [{"role": "user", "content": question}]})


def user(content):
    return [{"role": "user", "content": content}]


# ---------- The rules ----------

@pytest.mark.parametrize("question, reason", [
    (EASY, "short and simple"),
    (HARD, "asks for analysis"),
    ("What is wrong here? ```x = 1```", "contains code"),
    ("What is 20% of 80?", "has a calculation"),
    ("What is " + "very " * 40 + "long?", "long question"),
    ("What is a pan? What is a pot?", "several questions at once"),
    ("Blue or green?", "not clearly simple"),
])
def test_reasons(question, reason):
    assert classify(user(question)).reason == reason


def test_only_the_newest_question_counts():
    history = [*user(HARD), {"role": "assistant", "content": "..."}, *user(EASY)]
    assert not classify(history).hard
    assert not classify([{"role": "system", "content": "Compare and analyse."}, *user(EASY)]).hard


def test_images_go_to_the_strong_model_and_odd_messages_do_not_crash():
    text = {"type": "text", "text": EASY}
    assert not classify(user([text])).hard
    assert classify(user([text, {"type": "image_url"}])).hard
    for messages in ([{}], user(None), user([None]), [{"role": "system", "content": "x"}]):
        assert classify(messages).hard


def test_quality_of_the_rules_does_not_drop():
    path = Path(__file__).parent.parent / "data" / "routing_questions.json"
    unseen = [r for r in json.loads(path.read_text()) if r["set"] == "check"]
    wrong = [r for r in unseen if classify(user(r["question"])).hard != (r["label"] == "hard")]
    assert len(wrong) <= 8                                   # 80% right
    assert sum(r["label"] == "hard" for r in wrong) <= 1     # the serious kind of mistake


# ---------- In the gateway ----------

@pytest.mark.parametrize("question, route, provider", [
    (EASY, "fast", "groq"), (HARD, "smart", "gemini")])
def test_auto_picks_the_route(question, route, provider):
    internet, store = FakeInternet(groq=ok(), gemini=ok()), FakeStore()
    response = ask(internet, question, store=store)
    assert internet.called == [provider]
    assert response.headers["x-sentinel-route"] == route
    assert (store.calls[0].alias, store.calls[0].route) == ("auto", route)


def test_savings_are_estimated_only_for_the_easy_route():
    store = FakeStore()
    ask(FakeInternet(groq=ok()), EASY, store=store)
    ask(FakeInternet(gemini=ok()), HARD, store=store)
    ask(FakeInternet(groq=ok()), EASY, store=store, model="fast")  # the app chose, not auto
    # 5 tokens in, 2 out: strong 5x3 + 2x4 = 23, cheap 5x1 + 2x2 = 9, saved 14 (per million)
    assert [c.route_saved_usd for c in store.calls] == [Decimal("0.000014"), None, None]


def test_auto_with_one_choice_skips_the_rules_and_still_shows_savings():
    store = FakeStore()
    settings = replace(AUTO, auto={"easy": "fast", "hard": "fast"})
    response = ask(FakeInternet(groq=ok()), HARD, settings, store)
    assert response.headers["x-sentinel-route"] == "fast"
    assert response.headers["x-sentinel-route-reason"] == "default"
    assert "easy or hard?" not in [s["name"] for s in store.calls[0].steps]
    assert store.calls[0].route_saved_usd == Decimal("0.000014")


def test_auto_uses_the_other_route_when_one_has_no_key():
    settings = replace(AUTO, routes={"fast": [GROQ], "smart": []})
    assert ask(FakeInternet(groq=ok()), HARD, settings).headers["x-sentinel-route"] == "fast"
    assert ask(FakeInternet(), HARD, replace(AUTO, routes={"fast": [], "smart": []})
               ).json()["error"]["code"] == "no_api_key"


def test_auto_is_unknown_when_it_is_not_configured():
    assert ask(FakeInternet(), EASY, replace(AUTO, auto={})).status_code == 404


def test_failed_auto_call_is_logged_with_its_route():
    store = FakeStore()
    assert ask(FakeInternet(groq=failure(500)), EASY, store=store).status_code == 503
    assert store.calls[0].route == "fast"


def test_auto_and_fast_share_saved_answers():
    done = httpx.Response(200, json={"choices": [
        {"finish_reason": "stop", "message": {"content": "Hi"}}]})
    internet, store = FakeInternet(groq=done), FakeStore(cache_minutes=60)
    ask(internet, EASY, store=store)
    assert ask(internet, EASY, store=store, model="fast").headers["x-sentinel-cache"] == "hit"
