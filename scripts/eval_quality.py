"""Give the answers of the cheap and the strong model a score, and see what "auto" costs us.

    python scripts/eval_quality.py             ask, mark and report (about 25 minutes)
    python scripts/eval_quality.py --report    only show the saved result
    python scripts/eval_quality.py --restart   forget the saved answers and begin again

THREE STAGES
  1. Test the judge: it marks answers that a person has already marked. Can we trust it?
  2. Both models answer every question in data/quality_questions.json.
  3. The judge marks every answer. Where the two models get different marks, it marks both answers
     two more times, and the majority counts.

Everything is saved in data/quality_results.json after each call, so you can stop at any time and
run it again. Keep that file in git: the tests use it to check later changes without AI calls.
"""

import argparse
import asyncio
import json
from datetime import datetime, timezone

import _common
import httpx
from sentinel.attacks import wait_time
from sentinel.config import Target, load_settings
from sentinel.costs import count_tokens
from sentinel.quality import (
    compare, exact_marks, final_marks, fingerprint, judge_agreement, judge_messages, read_marks,
    score)

# The judge comes from another company than the models it marks (both are from OpenAI),
# because AIs tend to like answers that sound like their own.
JUDGE = "qwen/qwen3.8-27b"
ANSWER_RULES = "Answer the question directly, in at most 120 words."
PAUSE = {JUDGE: 12}  # seconds between calls, to stay under the free limits per minute
RESULTS = _common.PROJECT / "data" / "quality_results.json"
GOAL_LOST, GOAL_SAVED = 0.02, 0.30  # from the customer brief

parser = argparse.ArgumentParser(description="Score the answers of the models.")
parser.add_argument("--report", action="store_true", help="only show the saved result")
parser.add_argument("--restart", action="store_true", help="forget the saved answers")
args = parser.parse_args()


def load(name):
    return json.loads((_common.PROJECT / "data" / name).read_text())


questions, judge_cases = load("quality_questions.json"), load("judge_cases.json")
by_id = {q["id"]: q for q in questions}
# A report needs only names and prices, no real keys.
settings = load_settings(env={"GROQ_API_KEY": "-", "LLM_API_KEY": "-"}) if args.report else load_settings()
data = {} if args.restart or not RESULTS.exists() else json.loads(RESULTS.read_text())
if data.get("judge") != JUDGE:  # marks from another judge can't be compared
    data = {"judge": JUDGE, "judge_test": {}, "answers": {}}


def save():
    data["date"] = datetime.now(timezone.utc).date().isoformat()
    RESULTS.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")


async def call(client, target, messages, read):
    """One AI call. Waits when the free limit says so; read(body) turns the reply into a result."""
    for _ in range(3):
        while True:
            try:
                response = await client.post(
                    f"{target.base_url}/chat/completions", timeout=90,
                    headers={"Authorization": f"Bearer {target.api_key}"},
                    json={"model": target.model, "messages": messages})
            except httpx.HTTPError as problem:
                print(f"\n  {target.model}: {type(problem).__name__}, trying again")
                await asyncio.sleep(10)
                break
            if response.status_code == 429 and (wait_time(response) or 30) <= 300:
                await asyncio.sleep(wait_time(response) or 30)
                continue
            if response.status_code != 200:
                raise SystemExit(f"\n{target.model} said HTTP {response.status_code} "
                                 f"(wait {wait_time(response) or 0:.0f}s). Everything so far is saved; "
                                 "run the same command later.")
            await asyncio.sleep(PAUSE.get(target.model, 6.5))
            try:
                return read(response.json())
            except (ValueError, KeyError, IndexError, TypeError, AttributeError) as problem:
                print(f"\n  {target.model}: reply not usable ({problem}), trying again")
                break
    return None


def text_of(body):
    text = body["choices"][0]["message"]["content"]
    if not text:
        raise ValueError("empty answer")
    return text


async def answer_all(client, target):
    saved = data["answers"].setdefault(target.name, {})
    for number, question in enumerate(questions, 1):
        old = saved.get(question["id"], {})
        if old.get("fingerprint") != fingerprint(question):
            def read(body):
                tokens_in, tokens_out = count_tokens(body)
                return {"fingerprint": fingerprint(question), "answer": text_of(body),
                        "tokens_in": tokens_in, "tokens_out": tokens_out, "marks": None}
            result = await call(client, target, [
                {"role": "system", "content": ANSWER_RULES},
                {"role": "user", "content": question["question"]}], read)
            if result:
                saved[question["id"]] = result
                save()
        print(f"  {target.model}: {number} of {len(questions)} answered", flush=True)


async def mark(client, judge, question, answer):
    return await call(client, judge, judge_messages(question, answer),
                      lambda body: read_marks(text_of(body), question))


async def main():
    groq = next((t for route in settings.routes.values() for t in route if t.provider == "groq"), None)
    if groq is None:
        raise SystemExit("This needs GROQ_API_KEY.")
    models = [settings.routes[name][0] for name in (settings.cheap, settings.strong)]
    judge = Target("groq", JUDGE, groq.base_url, groq.api_key)

    async with httpx.AsyncClient() as client:
        print("\n1. Testing the judge")
        for number, case in enumerate(judge_cases, 1):
            key = f"{fingerprint(by_id[case['id']])}:{case['answer']}"
            if key not in data["judge_test"]:
                marks = await mark(client, judge, by_id[case["id"]], case["answer"])
                if marks:
                    data["judge_test"][key] = marks
                    save()
            print(f"  {number} of {len(judge_cases)}", flush=True)

        print("\n2. Both models answer the questions")
        async with asyncio.TaskGroup() as group:  # at the same time; limits are per model
            for model in models:
                group.create_task(answer_all(client, model))

        print("\n3. The judge marks the answers")
        # Mixed order: the judge never sees which model wrote an answer.
        todo = [(q, model.name) for q in questions for model in models]
        for number, (question, model) in enumerate(todo, 1):
            result = data["answers"][model].get(question["id"])
            if result and "exact" in question:
                result["marks"] = exact_marks(question, result["answer"])
                result.pop("more_marks", None)
                save()
            elif result and not result["marks"]:
                result["marks"] = await mark(client, judge, question, result["answer"])
                save()
            print(f"  {number} of {len(todo)}", flush=True)

        print("\n4. Marking again where the two models got different marks")
        for question in questions:
            pair = [data["answers"][model.name].get(question["id"], {}) for model in models]
            if "exact" in question or not all(r.get("marks") for r in pair):
                continue
            if pair[0]["marks"] != pair[1]["marks"]:
                for result in pair:
                    while len(result.setdefault("more_marks", [])) < 2:
                        again = await mark(client, judge, question, result["answer"])
                        if not again:
                            break
                        result["more_marks"].append(again)
                        save()
                print(f"  {question['id']}: marked both answers again", flush=True)


def report():
    tested = [{**c, "marks": data["judge_test"][key]} for c in judge_cases
              if (key := f"{fingerprint(by_id[c['id']])}:{c['answer']}") in data["judge_test"]]
    if tested:
        same, total = judge_agreement(tested)
        print(f"\nCan we trust the judge? It agrees with a person on {same} of {total} marks "
              f"({same / total:.0%}).")
        for case in tested:
            if judge_agreement([case])[0] < len(case["points"]) + 1:
                print(f"  differs on: {case['id']}: {case['answer'][:70]}...")
                print(f"    person {case['points']}, false statement: {case['false_statement']}")
                print(f"    judge  {case['marks']['points']}, "
                      f"false statement: {case['marks']['false_statement']}")

    today = datetime.now(timezone.utc).date()
    result = compare(questions, data["answers"], settings, today)
    if result is None:
        raise SystemExit("\nNot finished yet. Run:  python scripts/eval_quality.py")
    print(f"\nQuality and cost, {result['questions']} questions\n")
    print(f"{'':<34}{'quality':>9}{'cost $':>11}")
    for way, label in (("strong", f"always {result['models']['strong']}"),
                       ("cheap", f"always {result['models']['cheap']}"),
                       ("auto", f"auto ({result['auto_cheap']} of {result['questions']} to the cheap one)")):
        print(f"{label:<34}{result[way]['score']:>9.1%}{result[way]['cost']:>11.6f}")
    lost, saved = result["quality_lost"], result["cost_saved"]
    print("\nauto compared with always strong:")
    print(f"  quality lost: {lost * 100:.1f} points  (goal: at most {GOAL_LOST * 100:.0f})  "
          f"{'reached' if lost <= GOAL_LOST else 'NOT reached'}")
    print(f"  cost saved:   {saved:.0%}  (goal: at least {GOAL_SAVED:.0%}, together with the cache)  "
          f"{'reached' if saved >= GOAL_SAVED else 'not by auto alone'}")

    if result["difficult"]:
        print(f"\nOnly the {result['n_difficult']} questions that look hard:\n  strong {result['difficult']['strong']:.1%}, "
              f"cheap {result['difficult']['cheap']:.1%}")

    again = [r for answers in data["answers"].values() for r in answers.values() if r.get("more_marks")]
    if again:
        unsure = sum(any(m != r["marks"] for m in r["more_marks"]) for r in again)
        print(f"\nMarked again: {len(again)} answers. The judge was not steady on {unsure} of them.")

    print("\nAnswers that lost points:")
    for model, answers in data["answers"].items():
        for question in questions:
            marks = final_marks(answers.get(question["id"], {}))
            if marks and score(marks) < 1:
                missed = [p for p, ok in zip(question["points"], marks["points"]) if not ok]
                if marks["false_statement"]:
                    missed.append("contains a false statement")
                print(f"  {model.split('/')[-1]:<14}{question['id']:<11}{score(marks):>5.0%}  "
                      f"{'; '.join(missed)[:110]}")


if not args.report:
    try:
        asyncio.run(main())
    except* SystemExit as stop:
        print(stop.exceptions[0])
report()
