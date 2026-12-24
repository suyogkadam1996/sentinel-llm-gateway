"""The rules of the answer cache: what counts as "the same question", and what may be saved.

The saved answers themselves live in the database (see store.py).

SAME QUESTION means: same app, same messages, same settings, same models. One different
letter makes it a new question. That is strict, but it can never return a wrong answer.
"""

import hashlib
import json


def cache_key(app_id: int, payload: dict, models: list[str], check: str = "") -> str:
    """A fingerprint of the request. Two requests share an answer only if this is equal.

    app_id   keeps apps apart: sales never sees an answer that was made for support.
    models   makes old answers unused as soon as the routing table changes.
    check    does the same when the attack check changes. A saved answer skips the detector,
             so it may only be used if its question passed the check that is in force now.
    """
    question = {name: value for name, value in payload.items() if name != "stream"}
    # sort_keys: {"a": 1, "b": 2} and {"b": 2, "a": 1} mean the same, so they must match.
    text = json.dumps([app_id, models, check, question], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def may_use_cache(payload: dict) -> bool:
    """Tools look up live facts ("where is my order?"). A saved answer could be out of date."""
    return not payload.get("tools") and not payload.get("functions")


def may_save(status: int, body: dict) -> bool:
    """Save only complete, normal answers: no errors, no half answers cut off by a limit."""
    choices = body.get("choices")
    if status != 200 or not isinstance(choices, list) or not choices:
        return False
    return all(
        isinstance(choice, dict)
        and choice.get("finish_reason") == "stop"
        and isinstance(choice.get("message"), dict)
        and choice["message"].get("content")
        and not choice["message"].get("tool_calls")
        for choice in choices
    )
