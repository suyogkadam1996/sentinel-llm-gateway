"""Manage the apps that may use Sentinel.

    python scripts/apps.py create support-bot --budget 0.50
    python scripts/apps.py newkey support-bot        the old key stops working
    python scripts/apps.py budget support-bot 1.00
    python scripts/apps.py cache support-bot 60      save answers for 60 minutes (0 = off)
    python scripts/apps.py protect support-bot privacy off    stop hiding private details
    python scripts/apps.py protect support-bot attacks off    stop blocking attacks
    python scripts/apps.py disable support-bot
    python scripts/apps.py enable support-bot
"""

import argparse
import sys
from decimal import Decimal, InvalidOperation

import psycopg
from _common import run


def dollars(text: str) -> Decimal:
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("must be a number, like 0.50")
    if not amount.is_finite() or not 0 <= amount < 1_000_000:
        raise argparse.ArgumentTypeError("must be between 0 and 1,000,000")
    return amount


def minutes(text: str) -> int:
    if not text.isdecimal() or int(text) > 43_200:
        raise argparse.ArgumentTypeError("must be a whole number of minutes, 0 to 43200 (30 days)")
    return int(text)


parser = argparse.ArgumentParser(description="Manage the apps that may use Sentinel.")
actions = parser.add_subparsers(dest="action", required=True)
create = actions.add_parser("create", help="add an app and show its key once")
create.add_argument("name")
create.add_argument("--budget", type=dollars, default=Decimal("0.50"), help="dollars per day")
actions.add_parser("newkey", help="replace a lost key").add_argument("name")
budget = actions.add_parser("budget", help="change the daily budget")
budget.add_argument("name")
budget.add_argument("amount", type=dollars)
cache = actions.add_parser("cache", help="how long answers may be saved and reused")
cache.add_argument("name")
cache.add_argument("minutes", type=minutes)
protect = actions.add_parser("protect", help="switch a protection on or off")
protect.add_argument("name")
protect.add_argument("which", choices=["privacy", "attacks"])
protect.add_argument("state", choices=["on", "off"])
for action, text in [("disable", "block an app"), ("enable", "let it in again")]:
    actions.add_parser(action, help=text).add_argument("name")
args = parser.parse_args()

if args.action == "create":
    try:
        key = run(lambda store: store.create_app(args.name, args.budget))
    except psycopg.errors.UniqueViolation:
        sys.exit(f"An app called {args.name} already exists.")
    print(f"App {args.name} created, with ${args.budget} a day.")
    print("Copy this line now. The key is shown only once:\n")
    print(f"export SENTINEL_API_KEY={key}\n")
elif args.action == "newkey":
    key = run(lambda store: store.new_key(args.name))
    print(f"\nexport SENTINEL_API_KEY={key}\n" if key else f"There is no app called {args.name}.")
else:
    if args.action == "budget":
        found = run(lambda store: store.set_budget(args.name, args.amount))
    elif args.action == "protect":
        on = args.state == "on"
        found = run(lambda store: store.set_protection(args.name, args.which, on))
    elif args.action == "cache":
        found = run(lambda store: store.set_cache(args.name, args.minutes))
    else:
        found = run(lambda store: store.set_active(args.name, args.action == "enable"))
    print("Done." if found else f"There is no app called {args.name}.")
