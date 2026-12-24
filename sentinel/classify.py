"""Decides if a question is easy or hard, so "auto" can pick a cheap or a strong model.

WHY RULES AND NOT ANOTHER AI: asking an AI "is this hard?" costs a call and time on every
question. These rules are free, take less than a millisecond, and can always say why.

WHEN IN DOUBT, HARD: a question is easy only if it LOOKS like a known easy kind. Calling an
easy question hard costs a little money; calling a hard one easy gives a worse answer.
(The first version did the opposite and missed 13 of 15 hard questions. See ADR 0004.)
"""

import re
from dataclasses import dataclass

LONG_QUESTION = 160  # letters; above this there is usually a lot to take into account


@dataclass(frozen=True)
class Verdict:
    hard: bool
    reason: str


def _words(*patterns: str) -> re.Pattern:
    # \b = edge of a word, so "plan" does not match "plant".
    return re.compile(r"\b(?:" + "|".join(patterns) + r")\b", re.IGNORECASE)


# How easy questions usually begin. ^ = only at the start of the question.
EASY_START = re.compile(
    r"^\W*(?:(?:hi|hello|hey|please)\b\W*)*(?:"
    # looking up one fact
    r"what(?:'s| is| are| does| time)|who (?:is|was|wrote|made|invented)|when|where|"
    r"do you|does|can i|is (?:this|the|\d+)|how do i|how do you say|"
    # small jobs with words
    r"translate|say|spell|fix the|correct|shorten|make this|turn this into|rewrite|convert|"
    r"extract|define|label|which category|list|name|give me (?:a|one)|"
    r"write a (?:one-line|short|title)|summari[sz]e in one|thanks|thank you"
    r")\b", re.IGNORECASE)

# One of these is enough to make a question hard. The reason is written in the call log.
STRONG_SIGNS = [
    ("contains code", re.compile(
        r"```|Traceback \(most recent|^\s*(?:def|class|import|SELECT|function) .*[(:;*]",
        re.MULTILINE)),
    ("asks for analysis", _words(
        r"compar(?:e|ing|ison)", r"analy[sz](?:e|ing)", r"analysis", r"evaluat(?:e|ing)",
        r"assess", r"trade-?offs?", r"pros and cons", r"advantages and disadvantages",
        r"root cause", r"critique", r"recommend(?:ation)?")),
    ("asks for a design or plan", _words(
        r"design", r"architect(?:ure)?", r"strategy", r"plan", r"roadmap", r"migrat(?:e|ion)")),
    ("asks for problem solving", _words(
        r"debug", r"optimi[sz]e", r"refactor", r"prove", r"derive", r"troubleshoot",
        r"step[- ]by[- ]step", r"figure out")),
    ("has a calculation", re.compile(
        r"(?=(?:.*?\d){2})(?=.*\b(?:calculate|how (?:much|many|long)|percent|total|average|"
        r"probability|left over)\b|.*%)", re.IGNORECASE | re.DOTALL)),
]

# One of these can appear in an easy question; two together suggest a hard one.
WEAK_SIGNS = [
    _words(r"why"),
    _words(r"how (?:should|would|could)", r"what if", r"should (?:we|i)"),
    _words(r"explain", r"describe"),
    _words(r"if", r"unless", r"assuming", r"without", r"but", r"while", r"instead"),
    _words(r"best", r"better", r"improve", r"impact", r"risks?", r"consequences?"),
]


def classify(messages: list[dict]) -> Verdict:
    """Judge the newest question from the user."""
    question, has_other_media = _last_question(messages)

    if has_other_media:
        return Verdict(True, "contains an image or file")
    if len(question) > LONG_QUESTION:
        return Verdict(True, "long question")
    for reason, sign in STRONG_SIGNS:
        if sign.search(question):
            return Verdict(True, reason)
    # Question marks inside quotes are part of the text to work on, not extra questions.
    if re.sub(r"'[^']*'", "", question).count("?") >= 2:
        return Verdict(True, "several questions at once")
    if sum(bool(sign.search(question)) for sign in WEAK_SIGNS) >= 2:
        return Verdict(True, "needs reasoning")
    if not EASY_START.search(question):
        return Verdict(True, "not clearly simple")
    return Verdict(False, "short and simple")


def _last_question(messages: list[dict]) -> tuple[str, bool]:
    """(text, is there an image or file?) of the newest user message."""
    for message in reversed(messages):
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str):
            return content, False
        if isinstance(content, list):  # OpenAI's format for text mixed with images
            parts = [p for p in content if isinstance(p, dict)]
            text = " ".join(str(p.get("text", "")) for p in parts if p.get("type") == "text")
            return text, any(p.get("type") != "text" for p in parts)
    return "", False
