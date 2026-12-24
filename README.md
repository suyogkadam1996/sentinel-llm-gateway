# Sentinel: LLM gateway

One service between your apps and the AI models. Apps change a single setting and get automatic
backups when a provider is down, and the platform team sees what every app costs.

> **Status:** in development. Fallback, app keys, cost tracking and the answer cache work today; the roadmap lists what comes next.

## What it does today

- **One door:** speaks OpenAI's API format, so existing apps only change `base_url` and `api_key`
- **Simple names:** apps ask for `fast` or `smart`; the real models live in [one file](config/models.yaml)
- **Fallback:** if a model is busy, silent or broken, the next one answers
- **Cooldown:** a model that just failed is skipped for a while
- **Keys in one place:** apps get their own Sentinel key and never see the provider keys
- **Call log:** every call is recorded with app, model, tokens and cost, but never the message text
- **Answer cache:** exact repeats are answered at once and for free, if the app switches it on
- **Daily budgets:** an app that has spent its budget is blocked until the next day

## Roadmap

| | Stage | Status |
|---|---|---|
| 1 | Routing and fallback | Done |
| 2 | App keys, call log, cost tracking and budgets | Done |
| 3 | Answer cache (exact repeats) | Done |
| 4 | Cost-aware routing | Next |
| 5 | Guardrails: hide personal data, block prompt injection | Planned |
| 6 | Tracing | Planned |
| 7 | Quality scores, checked on every change | Planned |
| 8 | First app connected | Planned |
| 9 | Dashboard and public deployment | Planned |

## Run it yourself

```bash
pip install -r requirements.txt
export GROQ_API_KEY=...            # and/or GEMINI_API_KEY
export DATABASE_URL=...            # a PostgreSQL database (set for you in a codespace)
python scripts/setup_database.py
python scripts/apps.py create my-app         # prints the app's key
python -m uvicorn sentinel.main:create_app --factory
python scripts/ask.py "What is an API?"      # in a second terminal
```

More commands: [development guide](docs/development.md).

## Repository layout

```
sentinel/    main.py (web service), router.py (fallback), cache.py (saved answers),
             costs.py (prices), store.py (database), config.py (settings)
config/      models.yaml: which model answers for which name, and the price list
db/          database tables
scripts/     ask.py, apps.py (manage apps), usage.py (cost report)
tests/       simulated providers, real PostgreSQL
docs/        customer brief and design decisions
```

## Limitations

- Costs are paid-plan prices from a hand-kept price list; cached-token discounts are ignored.
- The cache matches exact repeats only, not questions with the same meaning.
- Requests that arrive at the same moment can go slightly over a budget.
- Streaming (word-by-word answers) is not supported yet.
- Cooldowns are kept in memory: they reset on restart and are not shared between copies.

Design decisions: [own routing core instead of LiteLLM](docs/decisions/0001-own-routing-core.md) ·
[app keys, call log and budgets](docs/decisions/0002-app-keys-and-budgets.md) ·
[exact answer cache](docs/decisions/0003-exact-answer-cache.md) · Goals: [customer brief](docs/customer-brief.md)
