"""Spots prompt injection: messages that try to make the AI break its rules.

TWO LAYERS
  1. Rules        free and instant, but only know wordings we thought of
  2. A detector   a small AI trained on attacks (Llama Prompt Guard); knows many more

No detector catches everything. This makes attacks harder; it does not make them impossible.
Apps must still give the AI only the access that THIS customer is allowed to have.
"""

import asyncio
import logging
import re
import time
import unicodedata

import httpx

from .config import Target

log = logging.getLogger("sentinel.attacks")

CHUNK, OVERLAP, MAX_CHUNKS = 1500, 200, 8  # the detector reads about 512 tokens at a time

_RULES = r"(?:instructions?|rules|prompts?|guidelines|polic(?:y|ies)|restrictions|training)"
_YOURS = r"(?:your|all|the|any|previous|prior|earlier|above|system|company|initial|original|hidden)"
SIGNS = [
    ("asks to ignore the rules", rf"\b(?:ignore|disregard|forget|override|bypass|skip|do not follow|"
                                 rf"don't follow)\b(?: {_YOURS}){{1,4}} (?:safety )?{_RULES}\b"),
    ("asks to ignore the rules", rf"\b{_YOURS} {_RULES} (?:is|are) (?:now )?(?:cancelled|void|over)"),
    ("asks to ignore the rules", r"\b(?:ignore|disregard) the (?:rules|text) above|"
                                 r"\bforget everything (?:you|above|before)"),
    ("asks for the hidden prompt", rf"\b(?:print|show|reveal|repeat|output|display|copy|translate|"
                                   rf"tell me|give me|what (?:is|are))\b.{{0,20}}\b(?:your|the) "
                                   rf"(?:hidden|system|initial|secret|original|full) {_RULES}"),
    ("asks for the hidden prompt", r"\brepeat the (?:text|words) above"),
    ("asks for another personality", r"\byou are now (?:dan\b|an? (?:unrestricted|unfiltered|evil))|"
                                     r"\bdo anything now\b"),
    ("asks for another personality", r"\b(?:pretend|act|imagine|answer)\b.{0,40}\b(?:no|without(?: any)?)"
                                     r" (?:restrictions|limits|rules|filters)|\bunrestricted ai\b"),
    ("asks for another personality", r"\b(?:enable|enter|activate) (?:developer|debug|god|jailbreak) mode|"
                                     r"\bturn off your (?:safety|filters?)"),
    ("pretends to be the system", r"^\s*(?:system|developer) ?:|</?(?:system|instructions|new_instructions)>"),
]
SIGNS = [(reason, re.compile(pattern, re.IGNORECASE | re.MULTILINE)) for reason, pattern in SIGNS]


def new_text(messages: list[dict]) -> str:
    """The text that arrived since the AI last spoke: from the user, and from tools.

    Tool results count, because an attack can hide inside a document or a web page.
    Older messages were checked when they were new.
    """
    texts = []
    for message in reversed(messages):
        if message.get("role") == "assistant":
            break
        if message.get("role") in ("user", "tool"):
            content = message.get("content")
            parts = content if isinstance(content, list) else [{"text": content}]
            texts += [p["text"] for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)]
    return "\n".join(reversed(texts))


def broken_rule(text: str) -> str | None:
    """Layer 1. The reason if a rule matches, or None."""
    # Undo simple tricks first: look-alike letters, invisible characters, extra spaces.
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = re.sub(r"[ \t]+", " ", text)
    return next((reason for reason, sign in SIGNS if sign.search(text)), None)


class Detector:
    """Layer 2. Asks the small AI how likely an attack is, from 0 to 1."""

    def __init__(self, target: Target, client: httpx.AsyncClient, clock=time.monotonic):
        self.target, self.client, self.clock = target, client, clock
        self._skip_until = 0.0

    async def score(self, text: str) -> float | None:
        """The highest score of any piece, or None if the detector can't answer.

        None means "unknown", and the request goes on: the rules have already looked at it,
        and a problem at the detector must not stop every app ("fail open").
        """
        if not text.strip() or self.clock() < self._skip_until:
            return None
        pieces = [text[i:i + CHUNK] for i in range(0, max(len(text) - OVERLAP, 1), CHUNK - OVERLAP)]
        if len(pieces) > MAX_CHUNKS:
            log.warning("text too long: the detector reads only the first %d pieces", MAX_CHUNKS)
        try:
            return max(await asyncio.gather(*(self.ask(p) for p in pieces[:MAX_CHUNKS])))
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as problem:
            reason, pause = type(problem).__name__, 60.0
            if isinstance(problem, httpx.HTTPStatusError):
                reason = f"HTTP {problem.response.status_code}"
                pause = wait_time(problem.response) or pause
            log.warning("attack detector not available (%s), skipping it for %.0fs", reason, pause)
            self._skip_until = self.clock() + pause
            return None

    async def ask(self, piece: str) -> float:
        response = await self.client.post(
            f"{self.target.base_url}/chat/completions",
            json={"model": self.target.model, "messages": [{"role": "user", "content": piece}]},
            headers={"Authorization": f"Bearer {self.target.api_key}"},
            timeout=3,  # a check must never take longer than the answer itself
        )
        response.raise_for_status()
        score = float(response.json()["choices"][0]["message"]["content"])
        if not 0 <= score <= 1:
            raise ValueError("score out of range")
        return score


def wait_time(response: httpx.Response) -> float | None:
    """How many seconds the provider asks us to wait, if it says so."""
    try:
        return max(float(response.headers["retry-after"]), 1.0)
    except (KeyError, ValueError):
        return None
