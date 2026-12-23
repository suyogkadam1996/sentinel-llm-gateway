"""Show what each app used and what it would cost on the paid plans.

    python scripts/usage.py          today (UTC)
    python scripts/usage.py --all    since the beginning
"""

import argparse

from _common import run

parser = argparse.ArgumentParser(description="Show usage and cost per app.")
parser.add_argument("--all", action="store_true", help="all time instead of today")
args = parser.parse_args()

rows = run(lambda store: store.usage(all_time=args.all))
if not rows:
    print("No apps yet. Create one:  python scripts/apps.py create my-app")

print(f"\nUsage {'since the beginning' if args.all else 'today (UTC)'}\n")
print(f"{'app':<18}{'calls':>6}{'backup':>8}{'blocked':>9}{'failed':>8}"
      f"{'tokens':>9}{'cost $':>12}{'budget/day $':>14}")
for r in rows:
    name = r["name"] if r["active"] else f"{r['name']} (off)"
    print(f"{name:<18}{r['calls']:>6}{r['by_backup']:>8}{r['blocked']:>9}{r['failed']:>8}"
          f"{r['tokens_in'] + r['tokens_out']:>9}{r['cost_usd']:>12.6f}"
          f"{r['daily_budget_usd'].normalize():>14f}")
print("\nbackup = answered by a second or third choice · blocked = over the daily budget")
unknown = sum(r["unknown_cost"] for r in rows)
if unknown:
    print(f"Note: the cost of {unknown} answered call(s) is unknown (no price or token count).")
