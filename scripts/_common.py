"""Shared by the scripts: finds the project and opens the database."""

import asyncio
import os
import sys
from pathlib import Path

import psycopg

# Lets "python scripts/apps.py" find the sentinel folder next door.
PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from sentinel.store import Store  # noqa: E402


def run(job):
    """Open the database, run job(store), and close it again."""

    async def main():
        store = Store(os.environ["DATABASE_URL"])
        await store.open()
        try:
            return await job(store)
        finally:
            await store.close()

    if "DATABASE_URL" not in os.environ:
        sys.exit("DATABASE_URL is not set. In a codespace, rebuild the container.")
    try:
        return asyncio.run(main())
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn):
        sys.exit("The database tables are missing or out of date. Run:  python scripts/setup_database.py")
    except psycopg.OperationalError:
        sys.exit("Can't reach the database. Is it running?")
