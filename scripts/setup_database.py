"""Create or update the database tables. Safe to run again: existing data is kept.

    python scripts/setup_database.py           the tables
    python scripts/setup_database.py --demo    also the demo accounts and sample traffic (web app)
    python scripts/setup_database.py --demo --cloud    the same, in a cloud database
                                               (asks for its address without showing it)
"""

import getpass
import os
import sys

from _common import run

if "--cloud" in sys.argv:
    # The address contains the password, so it is not shown and not kept in the terminal history.
    url = getpass.getpass("Paste the cloud database address (it stays invisible), then Enter: ").strip()
    if not url.startswith(("postgres://", "postgresql://")):
        sys.exit("That is not a PostgreSQL address. It should start with postgresql://")
    os.environ["DATABASE_URL"] = url


async def setup(store):
    await store.create_tables()
    if "--demo" in sys.argv:
        from sentinel.demo import create_demo
        print(await create_demo(store))

run(setup)
print("Database ready.")
