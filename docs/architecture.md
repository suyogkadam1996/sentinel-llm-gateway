# Architecture

![Architecture: people, interfaces, the gateway steps, AI models and data](images/architecture.png)

The process from a customer's question to the answer is in the [process flow](images/process-flow.png).

## Components

| File | Job |
|---|---|
| `sentinel/main.py` | The web service. Checks the app key, runs the steps in order, writes the call log |
| `sentinel/privacy.py` | Replaces private details with names such as `[EMAIL_1]`, and puts them back |
| `sentinel/attacks.py` | Rules for known attacks, the policy, and the detector that applies it |
| `sentinel/cache.py` | Decides what counts as the same question and what may be saved |
| `sentinel/router.py` | Asks the models in order: timeout, fallback, cooldown. Translates conversations between providers |
| `sentinel/classify.py` | Easy or hard? Switched off at the moment, see [ADR 0007](decisions/0007-quality-scores.md) |
| `sentinel/costs.py` | Tokens × the price that is valid on that day |
| `sentinel/tracing.py` | Times every step of a request |
| `sentinel/quality.py` | Scores answers and compares models |
| `sentinel/store.py` | Everything that talks to PostgreSQL |
| `ui/app.py`, `ui/gateway.py` | The web app, and the bridge that runs the gateway inside it |

## One request, step by step

```mermaid
sequenceDiagram
    participant A as App
    participant S as Sentinel
    participant D as PostgreSQL
    participant G as Groq
    participant M as Gemini
    A->>S: question + app key
    S->>D: which app? spent today?
    S->>S: hide private details, attack rules
    S->>D: saved answer?
    alt saved answer
        D-->>S: answer (still masked)
    else new question, budget left
        par at the same time
            S->>G: masked question
        and
            S->>G: attack detector: is this an attack?
        end
        opt Groq fails
            S->>M: the same question, translated for Gemini
        end
        S->>D: save the answer (masked)
    end
    S->>S: put private details back
    S->>D: call log: time, cost, steps (no text)
    S-->>A: answer
```

An answer leaves Sentinel only after the detector has spoken. Tools are run by the app after it receives the answer, so an attack can't trigger anything in the meantime.

## Security model

| Risk | Protection |
|---|---|
| Someone uses the gateway without permission | Every app has a random key; only a SHA-256 hash is stored. No database, no access |
| An AI provider key leaks | Provider keys live only in the environment of the gateway; apps never see them |
| Private details reach an AI provider | Masked before the call. The real values stay in memory for that one request |
| The log or cache becomes a privacy problem | The log has no text; saved answers are masked, off by default, and expire |
| Prompt injection | Rules, then a detector with our own policy. A strange detector reply counts as an attack |
| A stricter check is bypassed by an old saved answer | The version of the check is part of the cache key |
| One app spends everything | Daily budget per app, including the cost of attack checks |
| A harmful library update | Exact versions of direct dependencies; no large gateway library |

What stays the app's job: giving the AI only the access that the current customer has.

## When something breaks

| Problem | What happens |
|---|---|
| A model is slow or fails | The next one answers; the failed one is skipped for a while |
| All models fail | Error 503 with a time to try again |
| The attack detector is down | The rules still work, the request goes on, and the answer is not saved |
| The cache can't be read | The AI is asked as if there were no cache |
| The database is down | Nobody gets in, because keys can't be checked |

## Data

| Table | Content |
|---|---|
| `apps` | Name, key hash, daily budget, cache time, protection switches |
| `calls` | One line per request: app, model, tokens, cost, time, steps, result. Sample traffic is marked |
| `cached_answers` | Masked answers with an end time |
| `users` | People who may sign in to the web app (scrypt hashes) |

## Design decisions

| Decision | Record |
|---|---|
| Own routing core instead of LiteLLM | [0001](decisions/0001-own-routing-core.md) |
| App keys, a call log without text, daily budgets | [0002](decisions/0002-app-keys-and-budgets.md) |
| Exact answer cache, switched on per app | [0003](decisions/0003-exact-answer-cache.md) |
| Rules that split easy and hard questions (switched off) | [0004](decisions/0004-rule-based-routing.md) |
| Reversible masking, two layers against attacks | [0005](decisions/0005-privacy-and-attack-protection.md) |
| Traces in our own database | [0006](decisions/0006-tracing.md) |
| Quality exam, tested judge, build gate | [0007](decisions/0007-quality-scores.md) |
| Web app that runs the gateway in memory | [0008](decisions/0008-web-app-and-demo.md) |

## All known limitations

- Costs are paid-plan prices from a hand-kept price list; discounts for cached tokens are ignored.
- Requests that arrive at the same moment can go slightly over a budget.
- The cache matches exact repeats only, not questions with the same meaning.
- Cooldowns are kept in memory: they reset on restart and are not shared between copies.
- The detector is a preview model at Groq and has low limits on the free plan. Above them, only the rules protect.
- The exam compares two models; the Gemini backup is not scored. Test cases were written by the same author as the rules.
- Direct dependencies are pinned, but the packages they install in turn are not.
