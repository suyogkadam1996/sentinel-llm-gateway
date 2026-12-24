"""Tests against a real PostgreSQL.

They use their own database (sentinel_test), so your real apps and call log are not touched.
"""

import asyncio
import os
from decimal import Decimal

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from sentinel.store import Call, SavedAnswer, Store

MAIN_URL = os.environ.get("DATABASE_URL", "postgresql://sentinel:sentinel@localhost:5432/sentinel")
TEST_URL = make_conninfo(MAIN_URL, dbname="sentinel_test")


@pytest.fixture(scope="module", autouse=True)
def test_database():
    with psycopg.connect(MAIN_URL, autocommit=True, connect_timeout=5) as conn:
        conn.execute("DROP DATABASE IF EXISTS sentinel_test WITH (FORCE)")
        conn.execute("CREATE DATABASE sentinel_test")


def with_store(scenario):
    """Run a test scenario on empty tables."""

    async def main():
        store = Store(TEST_URL)
        await store.open()
        try:
            await store.create_tables()
            await store.create_tables()  # twice: it must be safe to repeat
            async with store.pool.connection() as conn:
                await conn.execute("TRUNCATE calls, cached_answers, apps")
            await scenario(store)
        finally:
            await store.close()

    asyncio.run(main())


async def sql(store, query):
    async with store.pool.connection() as conn:
        cursor = await conn.execute(query)
        return await cursor.fetchall() if cursor.description else None


def test_key_opens_the_door_but_is_not_stored():
    async def scenario(store):
        key = await store.create_app("support", Decimal("0.50"))
        assert (await store.find_app(key)).name == "support"
        assert await store.find_app(key + "x") is None
        assert await store.find_app("' OR 1=1 --") is None
        assert key not in str(await sql(store, "SELECT * FROM apps"))

    with_store(scenario)


def test_spending_counts_only_this_app_and_only_today():
    async def scenario(store):
        key = await store.create_app("support", Decimal(1))
        other = await store.create_app("sales", Decimal(1))
        mine, theirs = await store.find_app(key), await store.find_app(other)
        await store.record(Call("old", mine.id, "fast", cost_usd=Decimal("0.9")))
        await sql(store, "UPDATE calls SET created_at = now() - interval '25 hours'")
        await store.record(Call("a", mine.id, "fast", cost_usd=Decimal("0.00001234")))
        await store.record(Call("b", mine.id, "fast", cost_usd=None))
        await store.record(Call("c", theirs.id, "fast", cost_usd=Decimal("0.5")))
        assert (await store.find_app(key)).spent_today_usd == Decimal("0.00001234")

    with_store(scenario)


def test_disabled_app_is_locked_out_until_enabled():
    async def scenario(store):
        key = await store.create_app("support", Decimal(1))
        assert await store.set_active("support", False)
        assert await store.find_app(key) is None
        assert await store.set_active("support", True)
        assert await store.find_app(key)
        assert not await store.set_active("nobody", False)

    with_store(scenario)


def test_usage_report():
    async def scenario(store):
        app = await store.find_app(await store.create_app("support", Decimal(1)))
        await store.create_app("quiet", Decimal(1))
        await store.record(Call("1", app.id, "fast", attempts=1, input_tokens=10,
                                output_tokens=5, cost_usd=Decimal("0.02")))
        await store.record(Call("2", app.id, "fast", attempts=2))
        await store.record(Call("3", app.id, "fast", status=429, outcome="budget_exceeded"))
        await store.record(Call("4", app.id, "fast", status=503, outcome="all_providers_failed"))
        support, quiet = await store.usage()
        assert {k: support[k] for k in ("calls", "by_backup", "blocked", "failed", "unknown_cost")} \
            == {"calls": 4, "by_backup": 1, "blocked": 1, "failed": 1, "unknown_cost": 1}
        assert (support["tokens_in"], support["cost_usd"]) == (10, Decimal("0.02"))
        assert (quiet["name"], quiet["calls"], quiet["unknown_cost"]) == ("quiet", 0, 0)

    with_store(scenario)


def test_answers_are_kept_until_they_expire():
    async def scenario(store):
        key = await store.create_app("support", Decimal(1))
        assert (await store.find_app(key)).cache_minutes == 0  # off unless switched on
        assert await store.set_cache("support", 60)
        app = await store.find_app(key)
        saved = SavedAnswer({"text": "caf\u00e9 \u0000"}, "groq/m", Decimal("0.00001234"))
        await store.save_answer("q1", app, saved)
        await store.save_answer("q1", app, saved)  # the same question twice is fine
        assert await store.find_answer("q1") == saved
        assert await store.find_answer("q2") is None
        await sql(store, "UPDATE cached_answers SET expires_at = now() - interval '1 second'")
        assert await store.find_answer("q1") is None
        await store.save_answer("q2", app, saved)  # saving also clears out old answers
        assert await sql(store, "SELECT cache_key FROM cached_answers") == [("q2",)]

    with_store(scenario)


def test_switching_the_cache_off_deletes_only_that_apps_answers():
    async def scenario(store):
        for name in ("support", "sales"):
            key = await store.create_app(name, Decimal(1))
            await store.set_cache(name, 60)
            await store.save_answer(name, await store.find_app(key), SavedAnswer({}, "m", None))
        await store.set_cache("support", 0)
        assert await sql(store, "SELECT cache_key FROM cached_answers") == [("sales",)]

    with_store(scenario)


def test_usage_report_shows_savings():
    async def scenario(store):
        app = await store.find_app(await store.create_app("support", Decimal(1)))
        await store.record(Call("1", app.id, "fast", outcome="cache_hit", cost_usd=Decimal(0),
                                saved_usd=Decimal("0.03")))
        row = (await store.usage())[0]
        assert (row["cached"], row["saved_usd"], row["cost_usd"], row["unknown_cost"]) \
            == (1, Decimal("0.03"), 0, 0)

    with_store(scenario)


def test_usage_report_shows_auto_routing():
    async def scenario(store):
        app = await store.find_app(await store.create_app("support", Decimal(1)))
        await store.record(Call("1", app.id, "auto", route="fast", route_reason="short and simple",
                                route_saved_usd=Decimal("0.01")))
        await store.record(Call("2", app.id, "auto", route="smart", route_reason="long question"))
        await store.record(Call("3", app.id, "fast"))
        row = (await store.usage())[0]
        assert (row["auto_calls"], row["auto_fast"], row["route_saved_usd"]) == (2, 1, Decimal("0.01"))

    with_store(scenario)


def test_protection_is_on_by_default_and_can_be_switched_off():
    async def scenario(store):
        key = await store.create_app("support", Decimal(1))
        app = await store.find_app(key)
        assert app.hide_private and app.block_attacks
        assert await store.set_protection("support", "privacy", False)
        app = await store.find_app(key)
        assert not app.hide_private and app.block_attacks
        await store.record(Call("1", app.id, "fast", hidden=2))
        await store.record(Call("2", app.id, "fast", status=400, outcome="attack_blocked",
                                attack_reason="asks to ignore the rules"))
        await store.record(Call("3", app.id, "fast", attack_reason="watching: detector score 0.9"))
        row = (await store.usage())[0]
        assert (row["hidden"], row["attacks"], row["failed"], row["suspicious"]) == (2, 1, 0, 1)

    with_store(scenario)
