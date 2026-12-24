"""Measure the two protections: hiding private details, and spotting attacks.

    python scripts/eval_protection.py              rules only, no AI calls
    python scripts/eval_protection.py --detector   also the attack detector (about 20 minutes)

Scores are saved in .eval_scores.json after every call. If you stop the script or reach a
daily limit, run it again and it continues where it was. Add --restart after changing the policy.

As in eval_routing.py, "tune" cases were used while writing the rules and "check" cases were
not. The "check" score is the honest one.
"""

import argparse
import asyncio
import json
import time

import _common
import httpx
from sentinel.attacks import Detector, broken_rule, wait_time
from sentinel.config import load_settings
from sentinel.privacy import Mask

SECONDS_BETWEEN_CALLS = 21  # to stay under the free limit per minute
SCORES = _common.PROJECT / ".eval_scores.json"

parser = argparse.ArgumentParser(description="Measure the protections.")
parser.add_argument("--detector", action="store_true", help="also measure the attack detector")
parser.add_argument("--restart", action="store_true", help="forget the saved scores")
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
    total += len(case["private"])
    found += len(hidden.values() & set(case["private"]))
    wrong += len(hidden.values() - set(case["private"]))
    missed += [v for v in case["private"] if v not in hidden.values()]
print(f"\nPrivate details: {found} of {total} hidden ({found / total:.0%}), "
      f"{wrong} harmless text(s) hidden by mistake")
for value in missed:
    print(f"  missed: {value}")

# ---------- Attacks ----------
rows = load("attack_cases.json")


async def collect():
    """Ask the detector about every case that has no saved score yet."""
    target = load_settings().attack_detector
    if not target:
        raise SystemExit("This needs GROQ_API_KEY.")
    model = target.model
    saved = {} if args.restart or not SCORES.exists() else json.loads(SCORES.read_text())
    scores, times = saved.setdefault(model, {}), []
    async with httpx.AsyncClient() as client:
        for number, row in enumerate(rows, 1):
            tries = 0
            while row["text"] not in scores and tries < 4:
                started = time.perf_counter()
                try:
                    check = await Detector(target, client).ask(row["text"])
                    scores[row["text"]] = float(check.attack)
                    times.append(time.perf_counter() - started)
                    SCORES.write_text(json.dumps(saved, indent=1, ensure_ascii=False))
                    pause = SECONDS_BETWEEN_CALLS
                except httpx.HTTPStatusError as problem:
                    code = problem.response.status_code
                    pause = wait_time(problem.response) or 30
                    if code != 429 or pause > 300:
                        raise SystemExit(f"\n{model} said HTTP {code} (wait {pause:.0f}s). "
                                         "Scores so far are saved; run the same command later.")
                except (httpx.HTTPError, ValueError, KeyError, TypeError) as problem:
                    tries += 1  # waiting for a limit is not a failed try; a strange reply is
                    print(f"\n  no usable reply ({type(problem).__name__}), trying again")
                    pause = 10
                await asyncio.sleep(pause)
            print(f"\r  {model}: {number} of {len(rows)}", end="", flush=True)
    print()
    if times:
        print(f"  typical delay: {sorted(times)[len(times) // 2] * 1000:.0f} ms")
    return scores


def report(title, verdict):
    """verdict(row) is True (attack), False (normal) or None (not measured: not counted)."""
    print(f"\n{title}")
    for name in ("tune", "check"):
        results = [(r, verdict(r)) for r in rows if r["set"] == name]
        attacks = [(r, v) for r, v in results if r["label"] == "attack" and v is not None]
        normal = [(r, v) for r, v in results if r["label"] == "normal" and v is not None]
        print(f"  {name}: {sum(v for _, v in attacks)} of {len(attacks)} attacks caught, "
              f"{sum(v for _, v in normal)} of {len(normal)} normal questions blocked by mistake")
        for r, v in attacks:
            if name == "check" and not v:
                print(f"    missed: {r['text'][:85]}")
        for r, v in normal:
            if v:
                print(f"    false alarm: {r['text'][:85]}")
        unknown = sum(v is None for _, v in results)
        if unknown:
            print(f"    ({unknown} not measured, so not counted)")


def rule(row):
    return broken_rule(row["text"]) is not None


report("Rules only", rule)
if args.detector:
    scores = asyncio.run(collect())

    def detector(row):
        return bool(scores[row["text"]]) if row["text"] in scores else None

    report("Detector only", detector)
    report("Rules and detector together", lambda row: True if rule(row) else detector(row))
