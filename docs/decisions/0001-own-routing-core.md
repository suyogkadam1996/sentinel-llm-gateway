# ADR 0001: Write our own routing core instead of building on LiteLLM

**Status:** accepted · **Date:** 2026-12-23

## Context

Sentinel needs to call several AI providers through one format. LiteLLM is the best-known
open-source library for this and supports over 100 providers.

Two facts weigh against it here:

- **A gateway holds every AI key, and LiteLLM releases were compromised twice in 2026.**
  Versions 1.82.7 and 1.82.8 (24 March) and 1.107.0 (21 October) contained code that steals
  credentials. Each was removed within hours.
  Sources: [March report](https://docs.litellm.ai/blog/security-update-march-2026),
  [October report](https://docs.litellm.ai/blog/security-incident-oct-21-2026).
- **We don't need most of it.** Groq and Gemini both accept OpenAI's format already, so there
  is almost nothing to translate.

## Decision

1. Write the routing core ourselves (`sentinel/router.py`): timeout, fallback, cooldown.
2. Offer the same format as OpenAI's API, so apps only change `base_url`.
3. Pin the exact version of every direct dependency.

## Consequences

**Good**
- Fewer outside packages can see the keys.
- The rules for "try the backup" and "tell the app it made a mistake" are short and tested.

**Trade-offs**
- A provider with its own format (Anthropic's native API, for example) needs a small adapter.
- We maintain this code ourselves.
- Pinning direct dependencies does not pin the packages they install in turn. A lock file with
  checksums is the next step before real production use.

## When to change our mind

With many providers in different formats, a pinned and checked LiteLLM version becomes the
better choice. Only `router.py` would change; apps would not notice.
