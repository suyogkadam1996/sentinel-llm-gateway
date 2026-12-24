# ADR 0004: "auto" chooses a model with rules that assume "hard" when unsure

**Status:** switched off by [ADR 0007](0007-quality-scores.md) · **Date:** 2026-12-24

> The rules work as described, but our exam showed no better answers from the strong model on the
> questions they call hard. `auto` now sends everything to the cheap model.

## Context

The strong model costs about twice as much per token as the cheap one. App developers rarely
know in advance which question needs which, so Sentinel should be able to decide.

## Options

| Option | Good | Bad |
|---|---|---|
| Ask a small AI "is this hard?" | Understands any wording | An extra call and delay for every question, from a small daily allowance |
| Train a classifier | Accurate with enough data | Needs hundreds of labelled questions we don't have |
| **Rules** | Free, instant, explains itself | Knows only the patterns we wrote |

## Decision

Use rules (`sentinel/classify.py`). A question is easy only if it looks like a known easy kind.
Everything else goes to the strong model. The choice and the reason are logged for every call.

## What we measured

Questions were labelled by hand. "Unseen" means written before a rule change and not used to
write the rules.

| Version | Questions used for tuning | Unseen questions | Hard ones sent to the cheap model |
|---|---|---|---|
| 1: easy unless proven hard | 30 of 30 | 17 of 30 (57%) | 13 of 15 |
| 2: hard unless clearly easy | 59 of 60 | **32 of 40 (80%)** | **1 of 20** |

Version 1 looked perfect on its own questions and failed on new ones. Version 2 makes mostly the
cheap kind of mistake: 7 easy questions went to the strong model.

## Consequences

**Good**
- Apps can ask for `auto` and stop thinking about models.
- `python scripts/eval_routing.py` repeats the measurement for free, and a test stops the score
  from dropping unnoticed.

**Trade-offs**
- 40 questions written by the same author are a small test. Real traffic will differ.
- The easy patterns are English. Other languages go to the strong model: safe, but not cheaper.
- We don't know yet how much worse the cheap model's answers are. That needs the quality scores
  planned for a later stage.
- The reported saving is an estimate: it prices the same number of tokens on the strong model.

## When to change our mind

Once the call log and quality scores give us hundreds of labelled questions, train a small
classifier and compare it on the same unseen set.
