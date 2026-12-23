"""Works out what a call costs.

WHY Decimal AND NOT NORMAL NUMBERS: computers store 0.1 as 0.1000000000000000055...
Tiny errors add up over thousands of calls. Decimal keeps money exact.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Price:
    """Dollars per 1 million tokens, valid from a start date."""

    start: date
    input: Decimal
    output: Decimal


def count_tokens(body: dict) -> tuple[int | None, int | None]:
    """Read (input, output) tokens from a provider's reply. (None, None) if missing."""
    usage = body.get("usage")
    if not isinstance(usage, dict):
        return None, None
    tokens_in, tokens_out = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if not isinstance(tokens_in, int) or not isinstance(tokens_out, int):
        return None, None
    # Hidden "thinking" is charged as output. If a provider counts it only in the total,
    # the total is bigger than input + output, so take the larger number.
    total = usage.get("total_tokens")
    if isinstance(total, int):
        tokens_out = max(tokens_out, total - tokens_in)
    return tokens_in, tokens_out


def cost_of(prices: list[Price], day: date, tokens_in: int | None, tokens_out: int | None):
    """The cost in dollars, or None when we can't know it."""
    if tokens_in is None or tokens_out is None:
        return None
    valid = [p for p in prices if p.start <= day]
    if not valid:
        return None
    price = max(valid, key=lambda p: p.start)  # the newest price that has already started
    return (tokens_in * price.input + tokens_out * price.output) / MILLION
