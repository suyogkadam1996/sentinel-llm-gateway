"""Everything that talks to the database: apps, their keys, and the call log.

The rest of Sentinel never writes SQL. That keeps the database code in one place, and lets
tests of the web service use a simple stand-in instead.
"""

import hashlib
import secrets
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from psycopg.rows import class_row, dict_row
from psycopg_pool import AsyncConnectionPool

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "db"

# Midnight today, in UTC (world standard time), so every server agrees when a day starts.
TODAY = "date_trunc('day', now(), 'UTC')"


@dataclass(frozen=True)
class App:
    """An app that may use Sentinel, and what it has spent today."""

    id: int
    name: str
    daily_budget_usd: Decimal
    spent_today_usd: Decimal


@dataclass
class Call:
    """One line in the call log."""

    request_id: str
    app_id: int
    alias: str
    status: int = 200
    outcome: str = "ok"
    answered_by: str | None = None
    attempts: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None
    latency_ms: int = 0


def hash_key(key: str) -> str:
    """Turn a key into a fingerprint. It can't be turned back into the key.

    Passwords need a slow hash because people choose guessable ones. Our keys are long and
    random, so nobody can guess them, and a fast hash (SHA-256) is the right tool.
    """
    return hashlib.sha256(key.encode()).hexdigest()


class Store:
    def __init__(self, database_url: str):
        # A pool keeps a few connections open and lends them out. Opening a new
        # connection for every request would be slow.
        self.pool = AsyncConnectionPool(
            database_url, min_size=1, max_size=5, timeout=5, open=False
        )

    async def open(self):
        await self.pool.open()

    async def close(self):
        await self.pool.close()

    async def create_tables(self):
        async with self.pool.connection() as conn:
            for file in sorted(SCHEMA_DIR.glob("*.sql")):
                await conn.execute(file.read_text())

    # ---------- Used on every request ----------

    async def find_app(self, key: str) -> App | None:
        """Who does this key belong to, and what did they spend today?"""
        async with self.pool.connection() as conn:
            cursor = conn.cursor(row_factory=class_row(App))
            # %s is a placeholder: the value is sent separately from the SQL, so nobody
            # can sneak database commands into a key ("SQL injection").
            await cursor.execute(
                f"""SELECT id, name, daily_budget_usd,
                           (SELECT coalesce(sum(cost_usd), 0) FROM calls
                             WHERE app_id = apps.id AND created_at >= {TODAY}) AS spent_today_usd
                      FROM apps WHERE key_hash = %s AND active""",
                (hash_key(key),),
            )
            return await cursor.fetchone()

    async def record(self, call: Call):
        """Add one line to the call log."""
        async with self.pool.connection() as conn:
            await conn.execute(
                """INSERT INTO calls (request_id, app_id, alias, status, outcome, answered_by,
                                      attempts, input_tokens, output_tokens, cost_usd, latency_ms)
                   VALUES (%(request_id)s, %(app_id)s, %(alias)s, %(status)s, %(outcome)s,
                           %(answered_by)s, %(attempts)s, %(input_tokens)s, %(output_tokens)s,
                           %(cost_usd)s, %(latency_ms)s)""",
                vars(call),
            )

    # ---------- Used by the scripts ----------

    async def create_app(self, name: str, daily_budget_usd: Decimal) -> str:
        """Add an app and return its key. This is the only moment the key is visible."""
        key = f"sk-sentinel-{secrets.token_urlsafe(32)}"
        async with self.pool.connection() as conn:
            await conn.execute(
                "INSERT INTO apps (name, key_hash, daily_budget_usd) VALUES (%s, %s, %s)",
                (name, hash_key(key), daily_budget_usd),
            )
        return key

    async def set_budget(self, name: str, daily_budget_usd: Decimal) -> bool:
        return await self._change(
            "UPDATE apps SET daily_budget_usd = %s WHERE name = %s", (daily_budget_usd, name)
        )

    async def set_active(self, name: str, active: bool) -> bool:
        return await self._change("UPDATE apps SET active = %s WHERE name = %s", (active, name))

    async def _change(self, sql: str, values: tuple) -> bool:
        """Run a change. True if an app with that name existed."""
        async with self.pool.connection() as conn:
            return (await conn.execute(sql, values)).rowcount == 1

    async def usage(self, all_time: bool = False) -> list[dict]:
        """One line per app: calls, problems, backups used, tokens and cost."""
        period = "" if all_time else f"AND c.created_at >= {TODAY}"
        async with self.pool.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            await cursor.execute(
                f"""SELECT a.name, a.active, a.daily_budget_usd,
                           count(c.request_id)                                        AS calls,
                           count(*) FILTER (WHERE c.outcome = 'budget_exceeded')      AS blocked,
                           count(*) FILTER (WHERE c.status <> 200
                                              AND c.outcome <> 'budget_exceeded')     AS failed,
                           count(*) FILTER (WHERE c.status = 200 AND c.attempts > 1)  AS by_backup,
                           count(*) FILTER (WHERE c.status = 200 AND c.cost_usd IS NULL)
                                                                                      AS unknown_cost,
                           coalesce(sum(c.input_tokens), 0)                           AS tokens_in,
                           coalesce(sum(c.output_tokens), 0)                          AS tokens_out,
                           coalesce(sum(c.cost_usd), 0)                               AS cost_usd
                      FROM apps a LEFT JOIN calls c ON c.app_id = a.id {period}
                     GROUP BY a.id ORDER BY cost_usd DESC, a.name"""
            )
            return await cursor.fetchall()
