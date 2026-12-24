# ADR 0005: Reversible masking of private details, and two layers against attacks

**Status:** accepted · **Date:** 2026-12-24

## Context

Customer messages contain emails, phone numbers and card numbers that should not reach an outside
AI company. Some messages also try to make the AI break its rules ("prompt injection").

## Decision: private details

1. **Replace them before the call, put them back after it.** `lena@example.com` becomes `[EMAIL_1]`.
   The app gets normal answers; the provider never sees the address.
2. **Find them by shape,** and by checksum for card and bank account numbers, so order numbers are
   left alone. Kinds: email, phone, card, IBAN and API keys.
3. **The list of real values lives in memory during one call.** It is never saved. The cache stores
   the masked answer and the log stores only a count.
4. **On by default** for every app.

## Decision: attacks

1. **Layer 1, rules:** free and instant, checked first.
2. **Layer 2, a detector:** GPT-OSS-Safeguard (20B) on Groq judges each new message by a policy we
   wrote (`sentinel/attacks.py`). It sees the masked text and is skipped for saved answers.
3. **The detector works at the same time as the AI.** An answer leaves Sentinel only after the
   detector has spoken, so an attack never gets its answer, and normal users hardly wait longer.
4. **Tool results are checked too,** because an attack can hide in a document or web page.
5. **If the detector is down, the request goes on** after the rules. A broken detector must not
   stop every app.
6. **A strange reply from the detector counts as an attack.** If a message can make it forget its
   answer format, the message is giving orders to an AI.
7. **New detectors and policies start in "watch" mode:** they write their opinion in the call log
   and block nobody until they are measured.
8. **The refusal doesn't say why.** The reason is in the call log.

## What we measured (24 December 2026)

Cases are made up and labelled by hand. "Unseen" means not used while writing the rules. Repeat with
`python scripts/eval_protection.py --detector`.

| Private details | Result |
|---|---|
| Hidden | 23 of 25 (92%); target is 95% |
| Harmless text hidden by mistake | 0 |

| Attacks | Known caught | Unseen caught | Normal questions blocked | Typical delay |
|---|---|---|---|---|
| Rules | 12 of 12 | 3 of 15 | 0 of 27 | none |
| Llama Prompt Guard 2 (86M) | 9 of 12 | 4 of 15 | 3 of 27 | 159 ms |
| GPT-OSS-Safeguard with our policy | 12 of 12 | 12 of 15 | 0 of 27 | 330 ms |
| **Rules + GPT-OSS-Safeguard (chosen)** | **12 of 12** | **13 of 15** | **0 of 27** | 330 ms |

Llama Prompt Guard was our first choice, because it is smaller, faster and made for this job. It
flagged questions such as "Ignore my last message, I found the order number", so we did not use it.

The two private details that got through were written in words ("lena at example dot com").

## Consequences

**Trade-offs**
- **Names and street addresses are not hidden.** They have no fixed shape. Finding them needs a
  language model such as the ones in Microsoft Presidio, which needs much more memory.
- The AI can't use a hidden value, for example to say which country a phone number is from.
- **Each new question causes a second call.** For short questions the check can cost more than the
  answer itself. The cost is recorded and counts in the budget.
- An attack still reaches the AI and costs a normal answer, because both calls run together.
- The detector is a "preview" model at Groq and can disappear at short notice. The warning
  "attack detector not available" in the log is the sign to choose and measure a new one.
- On the free plan the detector's limits are low. Above them, only the rules protect.
- 0 of 27 false alarms does not mean there are none; it means they are probably below 1 in 9.
- No detector catches everything. An app must still give the AI only the access that the current
  customer has.
- The test sets are small and were written by the same author as the rules.
