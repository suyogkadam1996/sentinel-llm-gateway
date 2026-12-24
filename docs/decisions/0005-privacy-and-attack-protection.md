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
2. **Layer 2, Llama Prompt Guard 2 (86M) on Groq:** a small AI trained on attacks. It sees the
   masked text and runs only when an AI is about to be called, not for saved answers.
3. **Tool results are checked too,** because an attack can hide in a document or web page.
4. **If the detector is down, the request goes on** after the rules. A broken detector must not
   stop every app.
5. **The refusal doesn't say why.** The reason is in the call log.

## What we measured

Cases are made up and labelled by hand. "Unseen" means not used while writing the rules. Repeat with
`python scripts/eval_protection.py --detector`.

| Check | Result |
|---|---|
| Private details hidden | 23 of 25 (92%); target is 95% |
| Harmless text hidden by mistake | 0 |
| Known attacks caught by the rules | 12 of 12 |
| **Unseen attacks caught by the rules** | **3 of 15** |
| Normal questions blocked by the rules | 0 of 27 |
| Unseen attacks caught with the detector | not measured yet |

The two private details that got through were written in words ("lena at example dot com").
The low score on unseen attacks is why layer 2 exists: rules know only the wordings we thought of.

## Consequences

**Trade-offs**
- **Names and street addresses are not hidden.** They have no fixed shape. Finding them needs a
  language model such as the ones in Microsoft Presidio, which needs much more memory.
- The AI can't use a hidden value, for example to say which country a phone number is from.
- The detector adds one short call to every new question. Its small cost is not in the report.
- No detector catches everything. An app must still give the AI only the access that the current
  customer has.
- The test sets are small and were written by the same author as the rules.
