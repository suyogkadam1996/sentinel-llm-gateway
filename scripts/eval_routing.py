"""Measure how well "auto" separates easy from hard questions. Makes no AI calls.

    python scripts/eval_routing.py

data/routing_questions.json has two sets, labelled by hand:
  tune   used while writing the rules, so a good score here proves little
  check  never used to write the rules; this is the honest score
"""

import json

import _common  # noqa: F401  (makes the sentinel folder importable)
from sentinel.classify import classify

rows = json.loads((_common.PROJECT / "data" / "routing_questions.json").read_text())
for name in ("tune", "check"):
    group = [r for r in rows if r["set"] == name]
    results = [(r, classify([{"role": "user", "content": r["question"]}])) for r in group]
    right = [r for r, v in results if v.hard == (r["label"] == "hard")]
    too_weak = [r for r, v in results if r["label"] == "hard" and not v.hard]
    too_strong = [(r, v) for r, v in results if r["label"] == "easy" and v.hard]
    print(f"\n{name}: {len(right)} of {len(group)} right ({len(right) / len(group):.0%})")
    print(f"  hard question sent to the cheap model (hurts quality): {len(too_weak)}")
    for r in too_weak:
        print(f"    - {r['question'][:90]}")
    print(f"  easy question sent to the strong model (costs more):   {len(too_strong)}")
    for r, v in too_strong:
        print(f"    - {r['question'][:70]}  [{v.reason}]")
