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
print(f"{'app':<18}{'calls':>6}{'cached':>8}{'backup':>8}{'blocked':>9}{'failed':>8}"
      f"{'tokens':>9}{'cost $':>11}{'saved $':>11}{'budget $':>10}")
for r in rows:
    name = r["name"] if r["active"] else f"{r['name']} (off)"
    print(f"{name:<18}{r['calls']:>6}{r['cached']:>8}{r['by_backup']:>8}{r['blocked']:>9}{r['failed']:>8}"
          f"{r['tokens_in'] + r['tokens_out']:>9}{r['cost_usd']:>11.6f}"
          f"{r['saved_usd']:>11.6f}{r['daily_budget_usd'].normalize():>10f}")
print("\ncached = saved answer used again · backup = answered by a second or third choice")
print("blocked = over the daily budget")
cost, saved = sum(r["cost_usd"] for r in rows), sum(r["saved_usd"] for r in rows)
if saved:
    print(f"The cache saved {saved / (cost + saved):.0%} of the cost.")
unknown = sum(r["unknown_cost"] for r in rows)
if unknown:
    print(f"Note: the cost of {unknown} answered call(s) is unknown (no price or token count).")

auto, fast = sum(r["auto_calls"] for r in rows), sum(r["auto_fast"] for r in rows)
if auto:
    print(f"Auto sent {fast} of {auto} questions to the cheap model and saved about "
          f"${sum(r['route_saved_usd'] for r in rows):.6f} (estimate).")

hidden, attacks = sum(r["hidden"] for r in rows), sum(r["attacks"] for r in rows)
if hidden or attacks:
    print(f"Protection hid {hidden} private detail(s) and refused {attacks} attack(s).")
suspicious = sum(r["suspicious"] for r in rows)
if suspicious:
    print(f"The attack detector found {suspicious} more message(s) suspicious (not refused: watch mode).")
checks = sum(r["check_cost_usd"] for r in rows)
if checks:
    print(f"The attack checks cost ${checks:.6f}, on top of the costs above.")
