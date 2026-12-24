"""Accounts and sample traffic for the public demo. Everything here is made up.

The dashboard would be empty without traffic, so we add two weeks of calls from three invented apps.
They are marked (calls.sample), and the dashboard says that they are sample data.
"""

import random
import secrets
from decimal import Decimal

from .users import User

PASSWORD = "sentinel-demo"  # published on the sign-in page on purpose
ACCOUNTS = [
    User("maya@example.com", "Maya", "developer"),
    User("leo@example.com", "Leo", "platform"),
]
PLAYGROUND = "playground"  # the app that visitors of the demo use
PLAYGROUND_BUDGET = Decimal("0.05")

# name: (calls on a normal day, share from the cache, share refused, tokens in, tokens out, budget)
SAMPLE_APPS = {
    "support-bot": (42, 0.10, 0.03, 900, 160, "0.50"),
    "hr-helper": (18, 0.38, 0.01, 260, 190, "0.10"),
    "sales-writer": (11, 0.05, 0.00, 420, 520, "0.10"),
}
MODEL = "groq/openai/gpt-oss-20b"
PRICE_IN, PRICE_OUT = Decimal("0.17"), Decimal("0.36")


async def create_demo(store) -> str:
    for user in ACCOUNTS:
        await store.save_user(user, PASSWORD)

    async with store.pool.connection() as conn:
        for name, budget in [(PLAYGROUND, PLAYGROUND_BUDGET),
                             *((n, v[5]) for n, v in SAMPLE_APPS.items())]:
            # The keys are random and thrown away: nobody can use the sample apps, and the web app
            # makes a new key for the playground each time it starts.
            await conn.execute(
                """INSERT INTO apps (name, key_hash, daily_budget_usd, cache_minutes)
                   VALUES (%s, %s, %s, 60) ON CONFLICT (name) DO NOTHING""",
                (name, secrets.token_hex(32), budget))

        # Start again each time, so running this twice doesn't double the numbers.
        await conn.execute("DELETE FROM calls WHERE sample")
        ids = {name: id for id, name in await (await conn.execute("SELECT id, name FROM apps")).fetchall()}
        rows = _sample_calls(ids)
        async with conn.cursor() as cursor:
            await cursor.executemany(
                """INSERT INTO calls (request_id, app_id, alias, answered_by, status, outcome, attempts,
                                      input_tokens, output_tokens, cost_usd, saved_usd, check_cost_usd,
                                      hidden, latency_ms, sample, created_at)
                   VALUES (%s, %s, 'auto', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE,
                           now() - make_interval(mins => %s))""", rows)
    return f"Demo ready: {len(ACCOUNTS)} accounts and {len(rows)} sample calls."


def _sample_calls(ids: dict[str, int]) -> list[tuple]:
    dice = random.Random(7)  # the same "random" numbers every time
    rows = []
    for name, (per_day, cached, refused, tokens_in, tokens_out, _) in SAMPLE_APPS.items():
        for days_ago in range(1, 14):
            for _ in range(int(per_day * dice.uniform(0.6, 1.3))):
                a = int(tokens_in * dice.uniform(0.5, 1.6))
                b = int(tokens_out * dice.uniform(0.4, 1.8))
                cost = (a * PRICE_IN + b * PRICE_OUT) / 1_000_000
                check = Decimal("0.00007")
                hidden = dice.choice([0, 0, 0, 1, 2])
                chance = dice.random()
                if chance < cached:
                    result = (MODEL, 200, "cache_hit", 0, None, None, 0, cost, 0, hidden, 2)
                elif chance < cached + refused:
                    result = (None, 400, "attack_blocked", 0, None, None, None, None, 0, 0, 0)
                else:
                    result = (MODEL, 200, "ok", 1, a, b, cost, None, check, hidden,
                              int(dice.uniform(250, 1100)))
                minutes_ago = days_ago * 1440 - dice.randint(0, 1000)
                rows.append((f"sample_{secrets.token_hex(6)}", ids[name], *result, minutes_ago))
    return rows
