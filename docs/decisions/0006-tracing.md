# ADR 0006: Traces in our own database, without message text

**Status:** accepted · **Date:** 2026-12-24

## Context

A request now passes through up to ten steps. When it is slow or fails, we need to see which step
caused it. We also promised that Sentinel itself adds less than 50 ms for 95% of requests.

## Decision

1. **Every step is timed** (`sentinel/tracing.py`) and saved with the call log line, in the same
   write to the database.
2. **Traces hold names, times and short notes** ("miss", "HTTP 503"). Never questions or answers.
3. **"Added by Sentinel" = total time minus the time spent waiting for the AI's answer.** Waiting
   for the attack detector after the answer is there counts as added time, because we cause it.
4. **PostgreSQL first, no tracing product.** One table and one script answer our questions today.

## Consequences

**Good**
- `python scripts/trace.py req_...` shows every step of one request as a timeline.
- `python scripts/trace.py` shows how much time Sentinel adds.

**Trade-offs**
- The final write of the log line can't measure itself, so it is not included.
- Traces stop at Sentinel's door: they don't show what the app did before and after.
- There are no charts or alerts. If other teams need them, send the same steps to a tool such as
  Langfuse through the OpenTelemetry standard.
