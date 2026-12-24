"""Tests for the quality scores. No AI calls."""

import json
from datetime import date
from pathlib import Path

import pytest

from sentinel.config import load_settings
from sentinel.quality import compare, fingerprint, judge_agreement, judge_messages, read_marks, score

DATA = Path(__file__).parent.parent / "data"
QUESTIONS = json.loads((DATA / "quality_questions.json").read_text())
CASES = json.loads((DATA / "judge_cases.json").read_text())
SETTINGS = load_settings(env={"GROQ_API_KEY": "a", "LLM_API_KEY": "b"})
DAY = date(2026, 12, 24)
CHEAP, STRONG = "groq/openai/gpt-oss-20b", "groq/openai/gpt-oss-120b"

EASY = {"id": "e", "question": "What is an API?", "points": ["a"]}
HARD = {"id": "h", "question": "Compare two databases.", "points": ["a", "b", "c"]}


def result(question, points, wrong=False, tokens=1000):
    return {"fingerprint": fingerprint(question), "tokens_in": 0, "tokens_out": tokens,
            "marks": {"points": points, "false_statement": wrong}}


def test_score_counts_points_and_false_statements():
    assert score({"points": [True, True, False], "false_statement": False}) == 0.75
    assert score({"points": [True], "false_statement": True}) == 0.5


@pytest.mark.parametrize("reply", [
    '{"points": [true], "false_statement": false}',
    '<think>{maybe}</think>\n```json\n{"points": [true], "false_statement": false}\n```'])
def test_usable_replies(reply):
    assert read_marks(reply, EASY) == {"points": [True], "false_statement": False}


@pytest.mark.parametrize("reply", [
    "Great answer!", "{broken}", '{"points": [true, true], "false_statement": false}',
    '{"points": ["yes"], "false_statement": false}', '{"points": [true]}'])
def test_unusable_replies_are_never_guessed(reply):
    with pytest.raises(ValueError):
        read_marks(reply, EASY)


def test_judge_does_not_see_which_model_answered():
    text = str(judge_messages(HARD, "My answer"))
    assert "My answer" in text and "3. c" in text and "gpt" not in text


def test_auto_takes_the_cheap_answer_only_for_easy_questions():
    results = {
        CHEAP: {"e": result(EASY, [False]), "h": result(HARD, [False] * 3)},
        STRONG: {"e": result(EASY, [True]), "h": result(HARD, [True] * 3)}}
    found = compare([EASY, HARD], results, SETTINGS, DAY)
    assert (found["strong"]["score"], found["auto"]["score"]) == (1, 0.75)
    assert found["cheap"]["score"] == (0.5 + 0.25) / 2
    assert found["quality_lost"] == 0.25
    assert (found["auto_cheap"], found["worse_with_auto"]) == (1, ["e"])
    # 1000 tokens each: strong 2 x $0.71, auto $0.36 + $0.71 (per million x 1000)
    assert found["cost_saved"] == pytest.approx(1 - 1.07 / 1.42)


def test_missing_or_outdated_results_are_not_used():
    results = {m: {"e": result(EASY, [True])} for m in (CHEAP, STRONG)}
    assert compare([EASY], results, SETTINGS, DAY)
    assert compare([EASY, HARD], results, SETTINGS, DAY) is None
    assert compare([{**EASY, "points": ["changed"]}], results, SETTINGS, DAY) is None
    results[CHEAP]["e"]["marks"] = None
    assert compare([EASY], results, SETTINGS, DAY) is None


def test_question_files_are_complete():
    ids = [q["id"] for q in QUESTIONS]
    assert len(ids) == len(set(ids)) and all(q["points"] for q in QUESTIONS)
    points = {q["id"]: len(q["points"]) for q in QUESTIONS}
    assert all(len(c["points"]) == points[c["id"]] for c in CASES)
    perfect = [{**c, "marks": {k: c[k] for k in ("points", "false_statement")}} for c in CASES]
    same, total = judge_agreement(perfect)
    assert same == total == sum(len(c["points"]) + 1 for c in CASES)


def test_saved_quality_results_still_fit_the_routing_table():
    """The quality gate. It fails when someone changes a model or a question without measuring
    again. Skipped until the first measurement is saved."""
    path = DATA / "quality_results.json"
    if not path.exists():
        pytest.skip("no saved results yet: run scripts/eval_quality.py")
    answers = json.loads(path.read_text())["answers"]
    assert compare(QUESTIONS, answers, SETTINGS, DAY) is not None, (
        "The models or questions changed. Run scripts/eval_quality.py again.")
