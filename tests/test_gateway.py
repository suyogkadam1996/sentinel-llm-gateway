"""Tests for the gateway, using a pretend internet.

No real AI is called, so the tests are free, fast and give the same result every time.
`FakeInternet` plays the part of Groq and Gemini: each test decides what they reply.
"""

from datetime import date
from decimal import Decimal

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from fakes import APP_KEY, FakeStore
from sentinel.config import Settings, Target, load_settings
from sentinel.costs import Price
from sentinel.main import create_app
from sentinel.router import AllProvidersFailed, Router, clean_messages

GROQ = Target("groq", "small-model", "https://groq.test/v1", "groq-secret")
GEMINI = Target("gemini", "flash-model", "https://gemini.test/v1", "gemini-secret")
SETTINGS = Settings(
    routes={"fast": [GROQ, GEMINI], "smart": []},
    prices={"groq/small-model": [Price(date(2020, 1, 1), Decimal("1"), Decimal("2"))]},
)
QUESTION = {"model": "fast", "messages": [{"role": "user", "content": "Hi"}]}


def ok(text="Hello!"):
    return httpx.Response(200, json={
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2},
    })


def failure(status, code=None, headers=None):
    return httpx.Response(status, json={"error": {"message": "no", "code": code}}, headers=headers)


class FakeInternet:
    """Replies as told, and remembers every request it received."""

    def __init__(self, **replies):
        self.replies = replies  # e.g. groq=failure(503), gemini=ok()
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies[request.url.host.split(".")[0]]
        if isinstance(reply, Exception):
            raise reply
        return reply

    @property
    def called(self):
        return [r.url.host.split(".")[0] for r in self.requests]


def ask(internet, question=QUESTION, times=1, store=None, key=APP_KEY):
    """Start Sentinel on the fake internet, ask, and return the last response."""
    app = create_app(SETTINGS, store or FakeStore(), httpx.MockTransport(internet))
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    with TestClient(app) as client:
        for _ in range(times):
            response = client.post("/v1/chat/completions", json=question, headers=headers)
    return response


# ---------- The normal path ----------

def test_first_choice_answers():
    internet = FakeInternet(groq=ok("Hello from Groq"), gemini=ok())
    response = ask(internet)
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "Hello from Groq"
    assert response.headers["x-sentinel-answered-by"] == "groq/small-model"
    assert internet.called == ["groq"]


def test_real_model_and_key_are_filled_in_and_other_fields_pass_through():
    internet = FakeInternet(groq=ok())
    ask(internet, {**QUESTION, "temperature": 0.2, "tools": [{"type": "function"}]})
    sent = httpx.Response(200, content=internet.requests[0].content).json()
    assert sent["model"] == "small-model"
    assert sent["temperature"] == 0.2
    assert sent["tools"] == [{"type": "function"}]
    assert "stream" not in sent
    assert internet.requests[0].headers["authorization"] == "Bearer groq-secret"


# ---------- Fallback ----------

@pytest.mark.parametrize("problem", [
    failure(429), failure(500), failure(503), failure(401), failure(404), failure(413),
    failure(400, code="tool_use_failed"),
    httpx.Response(400, json=[{"error": {"code": 400, "message": "API key not valid."}}]),
    httpx.Response(200, text="<html>not json</html>"),
    httpx.ReadTimeout("silent"), httpx.ConnectError("down"),
])
def test_backup_answers_when_first_choice_fails(problem):
    internet = FakeInternet(groq=problem, gemini=ok("Hello from Gemini"))
    response = ask(internet)
    assert response.status_code == 200
    assert response.headers["x-sentinel-answered-by"] == "gemini/flash-model"
    assert response.headers["x-sentinel-attempts"] == "2"


def test_callers_mistake_is_returned_without_trying_backups():
    internet = FakeInternet(groq=failure(400, code="invalid_request"), gemini=ok())
    response = ask(internet)
    assert response.status_code == 400
    assert internet.called == ["groq"]


def test_gemini_style_error_list_is_unwrapped_for_the_app():
    mistake = httpx.Response(400, json=[{"error": {"code": 400, "message": "Bad field"}}])
    response = ask(FakeInternet(groq=failure(503), gemini=mistake))
    assert response.status_code == 400
    assert response.json()["error"]["message"] == "Bad field"


def test_all_failing_gives_a_clear_error_without_leaking_keys():
    response = ask(FakeInternet(groq=failure(503), gemini=httpx.ReadTimeout("silent")))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "all_providers_failed"
    assert "groq/small-model: http_503" in response.text
    assert int(response.headers["retry-after"]) >= 1
    assert "secret" not in response.text


def test_conversation_can_move_from_groq_to_gemini_and_back():
    call = {"id": "1", "type": "function", "function": {"name": "f", "arguments": "{}"}}
    signature = {"google": {"thought_signature": "abc"}}
    from_groq = [{"role": "assistant", "content": None, "reasoning": "hm", "tool_calls": [call, call]},
                 {"role": "tool", "tool_call_id": "1", "content": "42"}]
    for_gemini = clean_messages(from_groq, "gemini")
    assert "reasoning" not in for_gemini[0]
    first, second = for_gemini[0]["tool_calls"]
    assert first["extra_content"]["google"]["thought_signature"] == "skip_thought_signature_validator"
    assert "extra_content" not in second
    assert for_gemini[1] == from_groq[1]

    from_gemini = [{"role": "assistant", "tool_calls": [{**call, "extra_content": signature}]}]
    assert clean_messages(from_gemini, "gemini") == from_gemini  # its own signature is kept
    assert clean_messages(from_gemini, "groq")[0]["tool_calls"] == [call]


# ---------- Cooldown ----------

def test_failed_provider_is_skipped_on_the_next_question():
    internet = FakeInternet(groq=failure(503), gemini=ok())
    ask(internet, times=2)
    assert internet.called == ["groq", "gemini", "gemini"]


def test_too_long_request_does_not_block_the_model_for_others():
    internet = FakeInternet(groq=failure(413), gemini=ok())
    ask(internet, times=2)
    assert internet.called == ["groq", "gemini", "groq", "gemini"]


class FakeClock:
    now = 1000.0

    def __call__(self):
        return self.now


def test_rate_limited_model_returns_after_the_wait_the_provider_asked_for():
    import asyncio

    async def scenario():
        clock = FakeClock()
        internet = FakeInternet(groq=failure(429, headers={"retry-after": "10"}), gemini=ok())
        async with httpx.AsyncClient(transport=httpx.MockTransport(internet)) as client:
            router = Router(SETTINGS, client, clock=clock)
            await router.complete("fast", QUESTION)
            internet.replies["groq"] = ok()
            clock.now += 9   # too early: still skipped
            assert (await router.complete("fast", QUESTION)).target == GEMINI
            clock.now += 2   # 11 seconds have passed: used again
            assert (await router.complete("fast", QUESTION)).target == GROQ

    asyncio.run(scenario())


def test_error_says_when_to_try_again():
    import asyncio

    async def scenario():
        internet = FakeInternet(groq=failure(429, headers={"retry-after": "10"}), gemini=failure(500))
        async with httpx.AsyncClient(transport=httpx.MockTransport(internet)) as client:
            with pytest.raises(AllProvidersFailed) as caught:
                await Router(SETTINGS, client, clock=FakeClock()).complete("fast", QUESTION)
        assert caught.value.retry_after == 10  # the soonest of 10 and 60 seconds

    asyncio.run(scenario())


# ---------- Requests Sentinel refuses ----------

@pytest.mark.parametrize("change, status, code", [
    ({"model": "gpt-99"}, 404, "unknown_model"),
    ({"model": "smart"}, 503, "no_api_key"),
    ({"stream": True}, 400, "stream_not_supported"),
])
def test_refused_requests_never_reach_a_provider(change, status, code):
    internet = FakeInternet(groq=ok())
    response = ask(internet, {**QUESTION, **change})
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert internet.called == []


def test_empty_conversation_is_refused():
    assert ask(FakeInternet(), {"model": "fast", "messages": []}).status_code == 422


# ---------- Settings and information pages ----------

def test_routing_table_uses_only_providers_with_a_key():
    both = load_settings(env={"GROQ_API_KEY": "a", "LLM_API_KEY": "b"})
    assert [t.provider for t in both.routes["fast"]] == ["groq", "gemini", "groq"]
    only_gemini = load_settings(env={"LLM_API_KEY": "b"})
    assert [t.provider for t in only_gemini.routes["smart"]] == ["gemini"]


def test_keys_are_hidden_when_a_target_is_printed():
    assert "groq-secret" not in repr(GROQ)


def test_health_and_model_list():
    with TestClient(create_app(SETTINGS, FakeStore())) as client:
        health = client.get("/health")
        assert health.json()["models"]["fast"] == ["groq/small-model", "gemini/flash-model"]
        assert health.json()["status"] == "missing_api_keys"  # "smart" has none here
        assert "secret" not in health.text
        assert [m["id"] for m in client.get(
            "/v1/models", headers={"Authorization": f"Bearer {APP_KEY}"}).json()["data"]] == ["fast"]
        assert client.get("/v1/models").status_code == 401


# ---------- App keys ----------

@pytest.mark.parametrize("key", [None, "wrong", " "])
def test_no_valid_key_no_answer(key):
    internet, store = FakeInternet(groq=ok()), FakeStore()
    response = ask(internet, store=store, key=key)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_api_key"
    assert internet.called == [] and store.calls == []


def test_app_key_is_never_sent_to_a_provider():
    internet = FakeInternet(groq=ok())
    ask(internet)
    assert APP_KEY not in str(internet.requests[0].headers)


# ---------- Call log and costs ----------

def test_answered_call_is_logged_with_tokens_and_cost():
    store = FakeStore()
    response = ask(FakeInternet(groq=ok()), store=store)
    call = store.calls[0]
    assert (call.status, call.outcome, call.answered_by) == (200, "ok", "groq/small-model")
    assert (call.input_tokens, call.output_tokens) == (5, 2)
    assert call.cost_usd == Decimal("0.000009")  # (5 x $1 + 2 x $2) / 1 million
    assert response.headers["x-sentinel-cost-usd"] == "0.00000900"
    assert response.headers["x-sentinel-request-id"] == call.request_id


def test_model_without_a_price_has_unknown_cost_not_zero():
    store = FakeStore()
    response = ask(FakeInternet(groq=failure(503), gemini=ok()), store=store)
    assert store.calls[0].cost_usd is None
    assert "x-sentinel-cost-usd" not in response.headers


def test_failed_and_refused_calls_are_logged_too():
    store = FakeStore()
    ask(FakeInternet(groq=failure(503), gemini=failure(500)), store=store)
    ask(FakeInternet(), {**QUESTION, "model": "gpt-99"}, store=store)
    ask(FakeInternet(groq=failure(400, "bad")), store=store)
    assert [(c.status, c.outcome) for c in store.calls] == [
        (503, "all_providers_failed"), (404, "unknown_model"), (400, "rejected_by_provider")]
    assert store.calls[0].attempts == 2


def test_answer_still_arrives_when_the_log_cannot_be_saved():
    store = FakeStore(record_error=psycopg.OperationalError("disk full"))
    assert ask(FakeInternet(groq=ok()), store=store).status_code == 200


def test_nobody_gets_in_when_keys_cannot_be_checked():
    internet = FakeInternet(groq=ok())
    response = ask(internet, store=FakeStore(find_error=psycopg.OperationalError("secret host")))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"
    assert "secret host" not in response.text
    assert internet.called == []


# ---------- Budget ----------

def test_app_is_blocked_once_its_budget_is_spent():
    # Each answer costs $0.000009, so the second one passes the limit and the third is blocked.
    internet, store = FakeInternet(groq=ok()), FakeStore(budget="0.00001")
    response = ask(internet, times=3, store=store)
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "budget_exceeded"
    assert "$0.00001 " in response.json()["error"]["message"]
    assert 0 < int(response.headers["retry-after"]) <= 86401
    assert internet.called == ["groq", "groq"]
    assert store.calls[-1].outcome == "budget_exceeded"
