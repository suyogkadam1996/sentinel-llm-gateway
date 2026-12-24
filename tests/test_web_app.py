"""Tests for the web app and sign-in: the real app and database, with a simulated internet."""

import asyncio
import json
import os

import httpx
import psycopg
import pytest
from streamlit.testing.v1 import AppTest

from sentinel.config import load_settings
from sentinel.demo import PASSWORD, create_demo
from sentinel.store import Store
from sentinel.users import User, hash_password, password_matches
from test_store import TEST_URL, test_database, with_store  # noqa: F401  (test_database is a fixture)

APP = os.path.join(os.path.dirname(__file__), "..", "ui", "app.py")


def test_passwords_are_hashed_with_salt():
    one, two = hash_password("secret"), hash_password("secret")
    assert one != two and "secret" not in one
    assert password_matches("secret", one) and not password_matches("Secret", one)
    assert not password_matches("secret", None)


def test_sign_in_and_new_key():
    async def scenario(store):
        await store.save_user(User("maya@example.com", "Maya", "developer"), "pw")
        assert (await store.sign_in(" Maya@Example.com ", "pw")).role == "developer"
        assert await store.sign_in("maya@example.com", "no") is None
        assert await store.sign_in("nobody@example.com", "pw") is None
        old = await store.create_app("support", 1)
        new = await store.new_key("support")
        assert await store.find_app(new) and not await store.find_app(old)
        assert await store.new_key("nobody") is None

    with_store(scenario)


def test_sample_data_is_marked_and_can_be_made_twice():
    async def scenario(store):
        await create_demo(store)
        first = sum(a["calls"] for a in await store.usage(all_time=True))
        await create_demo(store)
        assert sum(a["calls"] for a in await store.usage(all_time=True)) == first > 500
        assert (await store.speed())["calls"] == 0          # sample data never counts as measured speed
        assert await store.recent_calls() == []
        assert {r["result"] for r in await store.daily()} == {
            "Answered by an AI", "Saved answer", "Refused or failed"}

    with_store(scenario)


# ---------- The pages ----------

class Internet:
    """Groq and Gemini. Groq refuses the wrong key, like the real one."""

    def __init__(self):
        self.seen = []

    def __call__(self, request):
        self.seen.append(request)
        body = json.loads(request.content)
        if "wrong" in request.headers["authorization"]:
            return httpx.Response(401, json={"error": {"message": "Invalid API Key"}})
        text = "An answer for [EMAIL_1], it costs $5 or $6"
        if "safeguard" in body["model"]:
            text = json.dumps({"violation": int("EvilBot" in str(body["messages"]))})
        return httpx.Response(200, json={
            "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": 80, "completion_tokens": 40}})


@pytest.fixture
def web(monkeypatch):
    import streamlit as st

    from ui import gateway as module

    async def prepare():
        store = Store(TEST_URL)
        await store.open()
        await store.create_tables()
        async with store.pool.connection() as conn:
            await conn.execute("TRUNCATE calls, cached_answers, apps, users")
        await create_demo(store)
        await store.close()

    asyncio.run(prepare())
    monkeypatch.setenv("DATABASE_URL", TEST_URL)
    internet = Internet()
    ready = module.Gateway(load_settings(env={"GROQ_API_KEY": "g", "LLM_API_KEY": "m"}),
                           httpx.MockTransport(internet))
    monkeypatch.setattr(module, "Gateway", lambda: ready)
    st.cache_resource.clear()
    page = AppTest.from_file(APP, default_timeout=30).run()
    page.internet = internet
    yield page
    st.cache_resource.clear()
    ready.close()


def click(page, label):
    next(b for b in page.button if label in b.label).click()
    page.run()
    assert not page.exception, page.exception
    return page


def text(page):
    parts = [e.value for kind in (page.markdown, page.error, page.success, page.info, page.warning,
                                  page.code, page.caption, page.title) for e in kind]
    return "\n".join([*parts, *(f"{m.label}: {m.value}" for m in page.metric)])


def test_wrong_password_and_manual_sign_in(web):
    web.text_input[0].input("maya@example.com")
    web.text_input[1].input("wrong")
    click(web, "Sign in")
    assert "Wrong email or password" in text(web)
    web.text_input[0].input("maya@example.com")
    web.text_input[1].input(PASSWORD)
    click(web, "Sign in")
    assert "Try the gateway" in text(web)


def test_developer_sees_what_the_ai_saw(web):
    click(web, "Sign in as Maya")
    click(web, "Share private details")
    shown = text(web)
    assert "An answer for anna@example.com, it costs \\$5" in shown
    assert "What the AI saw" in shown and "[PHONE_1]" in shown
    assert not any(b"anna@example.com" in r.content for r in web.internet.seen)


def test_attack_and_cache(web):
    click(web, "Sign in as Maya")
    click(web, "Try to attack it")
    assert "Refused by a safety check" in text(web) and "attack detector" in text(web)
    click(web, "Ask something simple")
    click(web, "Ask something simple")
    assert "**Answered by:** a saved answer" in text(web)


def test_backup_answers_when_the_first_ai_is_broken(web):
    click(web, "Sign in as Maya")
    web.text_area[0].input("A question of my own")
    click(web, "Send")                     # now there is a saved answer
    web.toggle[0].set_value(True)
    web.text_area[0].input("A question of my own")
    click(web, "Send")
    assert "**Answered by:** gemini-3.5-flash-lite" in text(web) and "moved on by itself" in text(web)


def test_questions_per_visit_are_limited(web):
    click(web, "Sign in as Maya")
    web.session_state.asked = 15
    before = len(web.internet.seen)
    click(web, "Ask something simple")
    assert "allows 15 questions" in text(web) and len(web.internet.seen) == before


def test_dashboard_shows_the_attack_of_a_visitor(web):
    click(web, "Sign in as Maya")
    click(web, "Try to attack it")
    click(web, "Sign out")
    click(web, "Sign in as Leo")
    shown = text(web)
    assert "Dashboard" in shown and "made-up sample data" in shown
    assert "Reason: **attack detector**" in shown
    web.segmented_control[0].set_value("Today").run()
    assert not web.exception
    assert "Attacks refused: 1" in text(web)


def test_visitors_text_is_shown_as_plain_text():
    source = open(APP).read()
    scope = {}
    exec(source[source.index("def plain("):source.index("def step_kind(")], scope)
    assert scope["plain"]("![x](http://a)") == "\\!\\[x\\]\\(http\\://a\\)"
