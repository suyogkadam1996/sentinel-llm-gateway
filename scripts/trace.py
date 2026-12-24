"""See where the time of a request went.

    python scripts/trace.py                  the 10 newest requests, and Sentinel's speed
    python scripts/trace.py --slowest        the 10 slowest requests
    python scripts/trace.py req_1a2b3c4d5e6f every step of one request
"""

import argparse
import sys

from _common import run

parser = argparse.ArgumentParser(description="See where the time of a request went.")
parser.add_argument("request_id", nargs="?")
parser.add_argument("--slowest", action="store_true")
args = parser.parse_args()

WIDTH = 40  # letters for the longest bar

if args.request_id:
    call = run(lambda store: store.one_call(args.request_id))
    if call is None:
        sys.exit("There is no trace for this request.")
    print(f"\n{call['request_id']}  app: {call['app']}  result: {call['outcome']}"
          + (f"  ({call['attack_reason']})" if call["attack_reason"] else ""))
    total = max(call["total_ms"], 1)
    for s in call["steps"]:
        # Each bar starts where the step started, so steps at the same time sit below each other.
        before = min(int(s["start"] / total * WIDTH), WIDTH - 1)
        length = min(max(round(s["ms"] / total * WIDTH), 1), WIDTH - before)
        bar = " " * before + "█" * length
        print(f"  {s['name']:<38}{s['ms']:>8.1f} ms  {bar:<{WIDTH}}  {s['note']}")
    print(f"\n  total {call['total_ms']} ms, of which Sentinel added {call['overhead_ms']} ms")
else:
    calls = run(lambda store: store.recent_calls(slowest=args.slowest))
    if not calls:
        sys.exit("No traces yet. Ask a question first.")
    print(f"\n{'request':<18}{'app':<16}{'result':<20}{'total ms':>9}{'added ms':>10}  answered by")
    for c in calls:
        print(f"{c['request_id']:<18}{c['app']:<16}{c['outcome']:<20}{c['total_ms']:>9}"
              f"{c['overhead_ms']:>10}  {c['answered_by'] or '-'}")
    speed = run(lambda store: store.speed())
    if speed["calls"]:
        print(f"\nTime added by Sentinel, over {speed['calls']} answered request(s): "
              f"typical {speed['overhead_p50']:.1f} ms, "
              f"95% are under {speed['overhead_p95']:.1f} ms (goal: under 50 ms)")
