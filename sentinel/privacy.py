"""Hides private details before a question leaves Sentinel, and puts them back in the answer.

EXAMPLE
  The app sends:     "Write to lena@example.com about her refund."
  The AI sees:       "Write to [EMAIL_1] about her refund."
  The AI answers:    "Dear customer, we wrote to [EMAIL_1]."
  The app receives:  "Dear customer, we wrote to lena@example.com."

The AI company never sees the real address. The list of what stands for what lives only in
memory during this one call; it is never saved or logged.

This finds things with a clear SHAPE. Names and street addresses have no fixed shape, so
they are NOT hidden.
"""

import copy
import re

NOTE = (
    "Words in square brackets such as [EMAIL_1] stand for hidden private details. "
    "Use them exactly as written."
)


def _card_is_real(text: str) -> bool:
    """The Luhn check: card numbers contain a built-in checksum, random numbers rarely fit."""
    digits = [int(d) for d in re.sub(r"\D", "", text)]
    doubled = [d if i % 2 == 0 else (d * 2 - 9 if d > 4 else d * 2)
               for i, d in enumerate(reversed(digits))]
    return sum(doubled) % 10 == 0


def _iban_is_real(text: str) -> bool:
    """Bank account numbers have a checksum too: the rearranged number mod 97 must be 1."""
    iban = text.replace(" ", "")
    return int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 == 1


def _looks_like_phone(text: str) -> bool:
    if re.search(r"\d{4}-\d\d-\d\d|\d\d?[./-]\d\d?[./-]\d{4}", text):  # a date
        return False
    if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", text):                   # a computer address (IP)
        return False
    digits = len(re.sub(r"\D", "", text))
    if text.startswith(("+", "00")):
        return 8 <= digits <= 15
    # Without a country code: 9 to 11 digits, in groups of at least 2 ("1 2 3 4..." is a list).
    return 9 <= digits <= 11 and all(len(g) > 1 for g in re.findall(r"\d+", text))


# Order matters: a card number must be found before the phone rule sees its digits.
FINDERS = [
    ("SECRET", re.compile(r"\b(?:sk|gsk|pk|ghp|github_pat|xoxb|AIza)[-_A-Za-z0-9]{20,}"), None),
    ("EMAIL", re.compile(r"[\w.+%'-]+@[\w-]+(?:\.[\w-]+)+"), None),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b"), _iban_is_real),
    ("CARD", re.compile(r"(?<![\w-])\d(?:[ -]?\d){12,18}(?![\w-])"), _card_is_real),
    ("PHONE", re.compile(r"(?<![\w.,/-])(?:\+|\(\+?)?\d[\d ()./-]{6,20}\d(?!\w)"), _looks_like_phone),
]
PLACEHOLDER = re.compile(r"\[?\b((?:SECRET|EMAIL|IBAN|CARD|PHONE)_\d+)\b\]?")


class Mask:
    """Remembers what stands for what, during one call."""

    def __init__(self, avoid: str = ""):
        self._avoid = avoid          # text that may already contain something like EMAIL_1
        self._names: dict[str, str] = {}   # lena@example.com -> EMAIL_1

    def __len__(self) -> int:
        return len(self._names)

    def values(self) -> set[str]:
        return set(self._names)

    def hide(self, text: str) -> str:
        for kind, pattern, is_real in FINDERS:
            def replace(match, kind=kind, is_real=is_real):
                value = match.group()
                if is_real and not is_real(value):
                    return value
                return f"[{self._name_for(kind, value)}]"
            text = pattern.sub(replace, text)
        return text

    def _name_for(self, kind: str, value: str) -> str:
        """The same value always gets the same name, so the AI can still follow the story."""
        if value not in self._names:
            number = 1
            while f"{kind}_{number}" in self._names.values() or f"{kind}_{number}" in self._avoid:
                number += 1
            self._names[value] = f"{kind}_{number}"
        return self._names[value]

    def restore(self, thing):
        """Put the real values back, in any mix of text, lists and dictionaries."""
        if isinstance(thing, str):
            values = {name: value for value, name in self._names.items()}
            return PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group()), thing)
        if isinstance(thing, list):
            return [self.restore(item) for item in thing]
        if isinstance(thing, dict):
            return {key: self.restore(value) for key, value in thing.items()}
        return thing


def mask_request(payload: dict) -> tuple[dict, Mask]:
    """A copy of the request with private details hidden, and the list to put them back."""
    payload = copy.deepcopy(payload)
    mask = Mask(avoid=str(payload["messages"]))

    if isinstance(payload.get("user"), str):  # some apps put an email address here
        payload["user"] = mask.hide(payload["user"])
    for message in payload["messages"]:
        content = message.get("content")
        if isinstance(content, str):
            message["content"] = mask.hide(content)
        elif isinstance(content, list):  # text mixed with images; only the text is changed
            for part in content:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    part["text"] = mask.hide(part["text"])
        for tool_call in message.get("tool_calls") or []:
            function = tool_call.get("function") if isinstance(tool_call, dict) else None
            if isinstance(function, dict) and isinstance(function.get("arguments"), str):
                function["arguments"] = mask.hide(function["arguments"])

    if len(mask):
        _add_note(payload["messages"])
    return payload, mask


def _add_note(messages: list[dict]):
    """Tell the AI what the brackets mean, so it doesn't change or "fix" them."""
    first = messages[0]
    if first.get("role") == "system" and isinstance(first.get("content"), str):
        first["content"] += "\n\n" + NOTE
    else:
        messages.insert(0, {"role": "system", "content": NOTE})
