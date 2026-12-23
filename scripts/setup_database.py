"""Create the database tables. Safe to run again: existing data is kept.

    python scripts/setup_database.py
"""

from _common import run

run(lambda store: store.create_tables())
print("Database ready.")
