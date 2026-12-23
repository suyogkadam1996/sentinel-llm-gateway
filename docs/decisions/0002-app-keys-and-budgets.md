# ADR 0002: App keys, a call log without message text, and daily budgets

**Status:** accepted · **Date:** 2026-12-23

## Context

The platform team has one AI bill and can't tell which app caused it. A bug in one app (a loop
that keeps asking) could spend everyone's money.

## Decision

1. **Each app gets its own key.** Only a SHA-256 hash is stored. The keys are 256 random bits,
   so they can't be guessed and don't need a slow password hash.
2. **Every call from a known app is logged,** including failed and refused ones: app, model,
   tokens, cost and time.
3. **Message text is never logged.** It may hold personal details, and cost tracking works without it.
4. **Prices have start dates,** and the cost is saved with each call. A price change never
   rewrites history. Gemini 3.8 Flash doubles on 1 January 2027, so this matters right away.
5. **Unknown cost stays empty, not zero.** Zero would hide a missing price; the report shows it.
6. **A daily budget per app.** When it is spent, Sentinel answers 429 until midnight UTC.
7. **If the database is down, nobody gets in** (503), because keys can't be checked. If only
   saving the log line fails, the app still gets its answer and the problem goes to the error log.

## Consequences

**Good**
- "Who spent what?" takes one command.
- A runaway app stops itself and leaves the others working.

**Trade-offs**
- The budget is checked before a call, but the cost is known only after it. The last call, and
  calls arriving at the same moment, can go slightly over. An exact limit would need to reserve
  money first, which is not worth the extra work at this size.
- PostgreSQL is now needed for every request.
- The price list is kept by hand and must be checked when providers change prices.
