# ADR 0003: An exact answer cache that each app must switch on

**Status:** accepted · **Date:** 2026-12-24

## Context

Many requests are repeats, and each repeat costs money, time and part of the small free daily
allowance. Saving answers fixes that, but it brings two risks: returning a wrong or outdated
answer, and keeping private details longer than needed.

## Decision

1. **Only exact repeats count.** Same app, messages, settings and models. The cache key is a
   SHA-256 hash of all of them, so the question itself is not stored.
2. **Off by default, switched on per app** with a time limit (`apps.py cache my-app 60`). Unlike
   the call log, the cache has to store answer text, so the owner of each app decides.
3. **Apps never share answers,** even for the same question.
4. **Never cached:** requests with tools (they look up live facts), errors, cut-off answers and
   answers that call a tool.
5. **A changed routing table makes old answers unused,** because the model names are in the key.
6. **A changed attack check makes old answers unused too.** A saved answer skips the attack detector,
   so its question must have passed the check that is in force now. (Added on 24 December 2026,
   after a real case: an answer saved in "watch" mode was still served once blocking was on.)
   Answers are not saved when the detector was down or found the message suspicious.
7. **The cache is checked before the budget.** A saved answer is free, so an app that spent its
   budget can still get it.
8. **A broken cache never blocks an answer.** Sentinel asks the AI as if there were no cache.
9. **PostgreSQL, not Redis.** It is already there and fast enough at this size.

## Consequences

**Good**
- Repeated questions are answered in milliseconds, at no cost, even when every provider is down.
- The usage report shows how much the cache saved.

**Trade-offs**
- "What is an API?" and "what's an API" are different questions here. Matching by meaning would
  catch more repeats, but it can return the answer to a different question, so it needs its own
  tests before it is allowed.
- A saved answer can be outdated until its time runs out. An app can send
  `x-sentinel-cache: skip` to get a new one.
- Two identical questions at the same moment both reach the AI.
- Chats that carry the customer's name or history rarely repeat exactly and gain little.
