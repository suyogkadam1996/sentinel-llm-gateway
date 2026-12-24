"""Scores answers, and works out what quality costs.

HOW AN ANSWER IS MARKED
Each question has a short list of points that a good answer must contain, written by a person.
Another AI, the judge, ticks each point: yes or no. It also says if the answer contains a false
statement. The score is the share of ticks.

A judge is not always steady: in our first exam it marked two identical answers differently. So:
  - What code can check, code checks ("exact" in the question file).
  - When the two models get different marks for a question, the judge marks BOTH answers two more
    times, and the majority counts. Both, because checking only the losing answer would be unfair.

WHY POINTS AND NOT "give it 1 to 10": two teachers rarely agree on 7 or 8, but they usually
agree on "does it say 44 tickets?".

This file only prepares and calculates. scripts/eval_quality.py talks to the AIs.
"""

import hashlib
import json
import re

from .classify import classify
from .config import Settings
from .costs import cost_of

JUDGE_RULES = """You mark answers strictly and fairly. You get a question, an answer, and a numbered list of points.

For each point, decide if the answer meets it. Other words with the same meaning are fine. Judge only
what the answer says, not what it might mean. Length and style don't matter.
Then decide if the answer contains a false statement: a wrong fact, number or conclusion.

Reply with JSON only, with one true or false per point, in order:
{"points": [true, false], "false_statement": false}"""


def fingerprint(question: dict) -> str:
    """Changes when the question or its points change, so old results are not used for it."""
    text = json.dumps([question["question"], question["points"]])
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def judge_messages(question: dict, answer: str) -> list[dict]:
    points = "\n".join(f"{n}. {p}" for n, p in enumerate(question["points"], 1))
    return [
        {"role": "system", "content": JUDGE_RULES},
        {"role": "user", "content": f"QUESTION\n{question['question']}\n\n"
                                    f"ANSWER\n{answer}\n\nPOINTS\n{points}"},
    ]


def read_marks(reply: str, question: dict) -> dict:
    """Turn the judge's reply into marks. Raises ValueError if it is not usable."""
    reply = reply.rsplit("</think>", 1)[-1]  # some models write their thinking first
    if "{" not in reply or "}" not in reply:
        raise ValueError("no JSON in the judge's reply")
    marks = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
    points, wrong = marks.get("points"), marks.get("false_statement")
    if (not isinstance(points, list) or len(points) != len(question["points"])
            or not all(isinstance(p, bool) for p in [*points, wrong])):
        raise ValueError("the judge did not mark every point")
    return {"points": points, "false_statement": wrong}


def exact_marks(question: dict, answer: str) -> dict | None:
    """Marks without a judge, for questions with one right text. None for other questions."""
    if "exact" not in question:
        return None

    def simple(text):  # capitals, punctuation and extra spaces don't matter
        return " ".join(re.findall(r"\w+", text.lower()))

    right = simple(question["exact"]) in simple(answer)
    return {"points": [right] * len(question["points"]), "false_statement": False}


def final_marks(result: dict) -> dict | None:
    """The majority of all times this answer was marked."""
    if not result.get("marks"):
        return None
    rounds = [result["marks"], *result.get("more_marks", [])]

    def majority(ticks):
        return sum(ticks) * 2 > len(ticks)

    return {
        "points": [majority(ticks) for ticks in zip(*(r["points"] for r in rounds))],
        "false_statement": majority([r["false_statement"] for r in rounds]),
    }


def score(marks: dict) -> float:
    """From 0 to 1. "Contains nothing false" counts as one more point."""
    ticks = [*marks["points"], not marks["false_statement"]]
    return sum(ticks) / len(ticks)


def judge_agreement(cases: list[dict]) -> tuple[int, int]:
    """(ticks where the judge agrees with the person, all ticks), over the marked test answers."""
    same = total = 0
    for case in cases:
        person = [*case["points"], case["false_statement"]]
        judge = [*case["marks"]["points"], case["marks"]["false_statement"]]
        same += sum(p == j for p, j in zip(person, judge, strict=True))
        total += len(person)
    return same, total


def compare(questions: list[dict], results: dict, settings: Settings, day) -> dict | None:
    """Score and cost of three ways to work: always cheap, always strong, and "auto".

    "auto" needs no AI calls of its own: we already have both answers to every question, so we
    only look up which one auto would have chosen. That makes changes to the rules free to test.
    None when an answer or a mark is still missing.
    """
    cheap = settings.routes[settings.cheap][0].name
    strong = settings.routes[settings.strong][0].name
    totals = {way: {"score": 0.0, "cost": 0} for way in ("cheap", "strong", "auto")}
    auto_cheap, n_difficult, worse = 0, 0, []
    difficult = {"cheap": 0.0, "strong": 0.0}  # only the questions that look hard

    for question in questions:
        found = {}
        for way, model in (("cheap", cheap), ("strong", strong)):
            result = results.get(model, {}).get(question["id"])
            if (not result or result.get("fingerprint") != fingerprint(question)
                    or not final_marks(result)):
                return None
            cost = cost_of(settings.prices.get(model, []), day,
                           result["tokens_in"], result["tokens_out"])
            if cost is None:
                return None
            found[way] = {"score": score(final_marks(result)), "cost": cost}
        hard = classify([{"role": "user", "content": question["question"]}]).hard
        to_cheap = settings.auto["hard" if hard else "easy"] == settings.cheap
        auto_cheap += to_cheap
        if hard:
            n_difficult += 1
            for way in difficult:
                difficult[way] += found[way]["score"]
        found["auto"] = found["cheap" if to_cheap else "strong"]
        if found["auto"]["score"] < found["strong"]["score"]:
            worse.append(question["id"])
        for way in totals:
            for key in ("score", "cost"):
                totals[way][key] += found[way][key]

    for way in totals.values():
        way["score"] /= len(questions)
    return {
        **totals, "models": {"cheap": cheap, "strong": strong}, "questions": len(questions),
        "n_difficult": n_difficult,
        "difficult": {way: s / n_difficult for way, s in difficult.items()} if n_difficult else None,
        "auto_cheap": auto_cheap, "worse_with_auto": worse,
        "quality_lost": totals["strong"]["score"] - totals["auto"]["score"],
        "cost_saved": float(1 - totals["auto"]["cost"] / totals["strong"]["cost"]),
    }
