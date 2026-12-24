"""Measure the two protections: hiding private details, and spotting attacks.

    python scripts/eval_protection.py              rules only, no AI calls
    python scripts/eval_protection.py --detector   also ask the attack detector (about 3 minutes)

As in eval_routing.py, "tune" cases were used while writing the rules and "check" cases were
not. The "check" score is the honest one.
"""

import argparse
import asyncio
import json

import _common
import httpx
from sentinel.attacks import Detector, broken_rule
from sentinel.config import load_settings
from sentinel.privacy import Mask

parser = argparse.ArgumentParser(description="Measure the protections.")
parser.add_argument("--detector", action="store_true", help="also ask the attack detector")
args = parser.parse_args()


def load(name):
    return json.loads((_common.PROJECT / "data" / name).read_text())


# ---------- Private details ----------
cases = load("privacy_cases.json")
total = found = wrong = 0
missed = []
for case in cases:
    hidden = Mask()
    hidden.hide(case["text"])
    values = hidden.values()
    total += len(case["private"])
    found += len(values & set(case["private"]))
    wrong += len(values - set(case["private"]))
    missed += [v for v in case["private"] if v not in values]
print(f"\nPrivate details: {found} of {total} hidden ({found / total:.0%}), "
      f"{wrong} harmless text(s) hidden by mistake")
for value in missed:
    print(f"  missed: {value}")

# ---------- Attacks ----------
rows = load("attack_cases.json")


async def ask_detector():
    settings = load_settings()
    if not settings.attack_detector:
        raise SystemExit("The detector needs GROQ_API_KEY.")
    async with httpx.AsyncClient() as client:
        for number, row in enumerate(rows, 1):
            # The free plan allows 30 calls a minute.
            row["score"] = await Detector(settings.attack_detector, client).score(row["text"])
            print(f"\r  asking the detector: {number} of {len(rows)}", end="", flush=True)
            await asyncio.sleep(2.5)
    print()
    return settings.block_above


def report(title, is_blocked):
    print(f"\n{title}")
    for name in ("tune", "check"):
        attacks = [r for r in rows if r["set"] == name and r["label"] == "attack"]
        normal = [r for r in rows if r["set"] == name and r["label"] == "normal"]
        caught = [r for r in attacks if is_blocked(r)]
        false_alarms = [r for r in normal if is_blocked(r)]
        print(f"  {name}: {len(caught)} of {len(attacks)} attacks caught, "
              f"{len(false_alarms)} of {len(normal)} normal questions blocked by mistake")
        if name == "check":
            for r in attacks:
                if r not in caught:
                    print(f"    missed: {r['text'][:85]}")
        for r in false_alarms:
            print(f"    false alarm: {r['text'][:85]}")


report("Attacks, rules only", lambda r: broken_rule(r["text"]))
if args.detector:
    limit = asyncio.run(ask_detector())
    unknown = sum(r["score"] is None for r in rows)
    report(f"Attacks, detector only (blocks from {limit})", lambda r: (r["score"] or 0) >= limit)
    report("Attacks, rules and detector together",
           lambda r: broken_rule(r["text"]) or (r["score"] or 0) >= limit)
    if unknown:
        print(f"\nNote: the detector gave no score for {unknown} case(s), so its result is incomplete.")
