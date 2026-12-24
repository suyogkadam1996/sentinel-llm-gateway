"""Everything that talks to the database: apps, their keys, the call log and saved answers.

The rest of Sentinel never writes SQL. That keeps the database code in one place, and lets
tests of the web service use a simple stand-in instead.
"""

import hashlib
import secrets
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from psycopg.rows import class_row, dict_row
from psycopg.types.json import Json
from psycopg_pool import AsyncConnectionPool

from .users import User, hash_password, password_matches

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
    cache_minutes: int = 0  # how long its answers may be saved; 0 = never
    hide_private: bool = True
    block_attacks: bool = True


@dataclass(frozen=True)
class SavedAnswer:
    """An answer from the cache, and what it cost when it was new."""

    answer: dict
    answered_by: str
    cost_usd: Decimal | None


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
    saved_usd: Decimal | None = None        # by the cache
    route: str | None = None                # for "auto": the name that was chosen
    route_reason: str | None = None
    route_saved_usd: Decimal | None = None  # by "auto" (an estimate)
    hidden: int = 0                         # private details hidden from the AI
    attack_reason: str | None = None        # why the message was refused as an attack
    check_cost_usd: Decimal = Decimal(0)    # what the attack check cost
    total_ms: int = 0
    overhead_ms: float = 0
    steps: list[dict] = field(default_factory=list)  # see tracing.py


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
            database_url, min_size=1, max_size=5, timeout=10, open=False,
            # Cloud databases close connections that were idle. Test one before lending it out.
            check=AsyncConnectionPool.check_connection,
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
                f"""SELECT id, name, daily_budget_usd, cache_minutes,
                           hide_private, block_attacks,
                           (SELECT coalesce(sum(coalesce(cost_usd, 0) + check_cost_usd), 0) FROM calls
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
                                      attempts, input_tokens, output_tokens, cost_usd, latency_ms,
                                      saved_usd, route, route_reason, route_saved_usd,
                                      hidden, attack_reason, check_cost_usd, total_ms, overhead_ms, steps)
                   VALUES (%(request_id)s, %(app_id)s, %(alias)s, %(status)s, %(outcome)s,
                           %(answered_by)s, %(attempts)s, %(input_tokens)s, %(output_tokens)s,
                           %(cost_usd)s, %(latency_ms)s, %(saved_usd)s,
                           %(route)s, %(route_reason)s, %(route_saved_usd)s,
                           %(hidden)s, %(attack_reason)s, %(check_cost_usd)s, %(total_ms)s,
                           %(overhead_ms)s, %(steps)s)""",
                {**vars(call), "steps": Json(call.steps)},
            )

    async def find_answer(self, key: str) -> SavedAnswer | None:
        """A saved answer that is still fresh, or None."""
        async with self.pool.connection() as conn:
            cursor = conn.cursor(row_factory=class_row(SavedAnswer))
            await cursor.execute(
                """SELECT answer, answered_by, cost_usd FROM cached_answers
                    WHERE cache_key = %s AND expires_at > now()""",
                (key,),
            )
            return await cursor.fetchone()

    async def save_answer(self, key: str, app: App, saved: SavedAnswer):
        """Keep an answer for as long as this app allows, and clear out old ones."""
        async with self.pool.connection() as conn:
            await conn.execute("DELETE FROM cached_answers WHERE expires_at <= now()")
            await conn.execute(
                """INSERT INTO cached_answers
                          (cache_key, app_id, answer, answered_by, cost_usd, expires_at)
                   VALUES (%s, %s, %s, %s, %s, now() + make_interval(mins => %s))
                   ON CONFLICT (cache_key) DO UPDATE
                      SET answer = EXCLUDED.answer, answered_by = EXCLUDED.answered_by,
                          cost_usd = EXCLUDED.cost_usd, expires_at = EXCLUDED.expires_at""",
                (key, app.id, Json(saved.answer), saved.answered_by, saved.cost_usd,
                 app.cache_minutes),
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

    async def new_key(self, name: str) -> str | None:
        """Give an app a new key; the old one stops working. None if there is no such app."""
        key = f"sk-sentinel-{secrets.token_urlsafe(32)}"
        found = await self._change(
            "UPDATE apps SET key_hash = %s WHERE name = %s", (hash_key(key), name))
        return key if found else None

    async def set_budget(self, name: str, daily_budget_usd: Decimal) -> bool:
        return await self._change(
            "UPDATE apps SET daily_budget_usd = %s WHERE name = %s", (daily_budget_usd, name)
        )

    async def set_active(self, name: str, active: bool) -> bool:
        return await self._change("UPDATE apps SET active = %s WHERE name = %s", (active, name))

    async def set_protection(self, name: str, which: str, on: bool) -> bool:
        # Column names can't be placeholders, so we choose from a fixed list of two.
        column = {"privacy": "hide_private", "attacks": "block_attacks"}[which]
        return await self._change(f"UPDATE apps SET {column} = %s WHERE name = %s", (on, name))

    async def set_cache(self, name: str, minutes: int) -> bool:
        """Change how long answers are kept. Answers saved under the old rule are deleted."""
        async with self.pool.connection() as conn:  # both changes happen, or neither
            await conn.execute(
                "DELETE FROM cached_answers WHERE app_id = (SELECT id FROM apps WHERE name = %s)",
                (name,),
            )
            result = await conn.execute(
                "UPDATE apps SET cache_minutes = %s WHERE name = %s", (minutes, name)
            )
            return result.rowcount == 1

    async def _change(self, sql: str, values: tuple) -> bool:
        """Run a change. True if an app with that name existed."""
        async with self.pool.connection() as conn:
            return (await conn.execute(sql, values)).rowcount == 1

    async def usage(self, all_time: bool = False) -> list[dict]:
        """One line per app: calls, saved answers, backups, problems, tokens and cost."""
        period = "" if all_time else f"AND c.created_at >= {TODAY}"
        async with self.pool.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            await cursor.execute(
                f"""SELECT a.name, a.active, a.daily_budget_usd,
                           count(c.request_id)                                        AS calls,
                           count(*) FILTER (WHERE c.outcome = 'cache_hit')            AS cached,
                           count(*) FILTER (WHERE c.outcome = 'budget_exceeded')      AS blocked,
                           count(*) FILTER (WHERE c.status <> 200
                                              AND c.outcome NOT IN
                                                  ('budget_exceeded', 'attack_blocked'))
                                                                                      AS failed,
                           count(*) FILTER (WHERE c.outcome = 'attack_blocked')       AS attacks,
                           count(*) FILTER (WHERE c.attack_reason LIKE 'watching:%%')
                                                                                      AS suspicious,
                           coalesce(sum(c.hidden), 0)                                 AS hidden,
                           count(*) FILTER (WHERE c.status = 200 AND c.attempts > 1)  AS by_backup,
                           count(*) FILTER (WHERE c.status = 200 AND c.cost_usd IS NULL)
                                                                                      AS unknown_cost,
                           coalesce(sum(c.input_tokens), 0)                           AS tokens_in,
                           coalesce(sum(c.output_tokens), 0)                          AS tokens_out,
                           coalesce(sum(c.cost_usd), 0)                               AS cost_usd,
                           coalesce(sum(c.check_cost_usd), 0)                         AS check_cost_usd,
                           coalesce(sum(c.saved_usd), 0)                              AS saved_usd,
                           count(*) FILTER (WHERE c.route IS NOT NULL)                AS auto_calls,
                           count(*) FILTER (WHERE c.route = 'fast')                   AS auto_fast,
                           coalesce(sum(c.route_saved_usd), 0)                        AS route_saved_usd
                      FROM apps a LEFT JOIN calls c ON c.app_id = a.id {period}
                     GROUP BY a.id ORDER BY sum(c.cost_usd) DESC NULLS LAST, a.name"""
            )
            return await cursor.fetchall()

    async def recent_calls(self, limit: int = 10, slowest: bool = False) -> list[dict]:
        """The newest (or the slowest) calls that have a trace."""
        order = "c.total_ms DESC" if slowest else "c.created_at DESC"
        return await self._read(
            f"""SELECT c.request_id, a.name AS app, c.outcome, c.answered_by, c.total_ms,
                       c.overhead_ms, c.steps
                  FROM calls c JOIN apps a ON a.id = c.app_id
                 WHERE c.steps IS NOT NULL ORDER BY {order} LIMIT %s""", (limit,))

    async def one_call(self, request_id: str) -> dict | None:
        rows = await self._read(
            """SELECT c.*, a.name AS app FROM calls c JOIN apps a ON a.id = c.app_id
                WHERE c.request_id = %s AND c.steps IS NOT NULL""", (request_id,))
        return rows[0] if rows else None

    async def speed(self) -> dict:
        """How much time Sentinel adds. p95 = 95 of 100 requests are faster than this."""
        rows = await self._read(
            """SELECT count(*) AS calls,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY overhead_ms)  AS overhead_p50,
                      percentile_cont(0.95) WITHIN GROUP (ORDER BY overhead_ms) AS overhead_p95
                 FROM calls WHERE steps IS NOT NULL AND outcome = 'ok'""")
        return rows[0]

    async def daily(self, days: int = 14) -> list[dict]:
        """How many requests per day, and how they ended."""
        return await self._read(
            """SELECT (created_at AT TIME ZONE 'UTC')::date AS day,
                      CASE WHEN outcome = 'ok' THEN 'Answered by an AI'
                           WHEN outcome = 'cache_hit' THEN 'Saved answer'
                           ELSE 'Refused or failed' END AS result,
                      count(*) AS requests
                 FROM calls WHERE created_at >= now() - make_interval(days => %s)
                GROUP BY 1, 2 ORDER BY 1, 2""", (days,))

    # ---------- Used by the web app ----------

    async def save_user(self, user: User, password: str):
        async with self.pool.connection() as conn:
            await conn.execute(
                """INSERT INTO users (email, name, role, password_hash) VALUES (%s, %s, %s, %s)
                   ON CONFLICT (email) DO UPDATE SET name = EXCLUDED.name, role = EXCLUDED.role,
                                                     password_hash = EXCLUDED.password_hash""",
                (user.email, user.name, user.role, hash_password(password)))

    async def sign_in(self, email: str, password: str) -> User | None:
        rows = await self._read("SELECT * FROM users WHERE email = %s", (email.strip().lower(),))
        row = rows[0] if rows else None
        if not password_matches(password, row["password_hash"] if row else None):
            return None
        return User(row["email"], row["name"], row["role"])

    async def _read(self, sql: str, values: tuple = ()) -> list[dict]:
        async with self.pool.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            await cursor.execute(sql, values)
            return await cursor.fetchall()
