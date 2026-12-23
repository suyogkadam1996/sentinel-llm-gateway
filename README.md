# Sentinel: LLM gateway

One service between your apps and the AI models. Apps change a single setting and get automatic
backups when a provider is down.

> **Status:** in development. Routing and fallback work today; the roadmap lists what comes next.

## What it does today

- **One door:** speaks OpenAI's API format, so existing apps only change `base_url`
- **Simple names:** apps ask for `fast` or `smart`; the real models live in [one file](config/models.yaml)
- **Fallback:** if a model is busy, silent or broken, the next one answers
- **Cooldown:** a model that just failed is skipped for a while
- **Keys in one place:** apps never see the provider keys

## Roadmap

| | Stage | Status |
|---|---|---|
| 1 | Routing and fallback | Done |
| 2 | App keys, call log, cost tracking and budgets | Next |
| 3 | Answer cache | Planned |
| 4 | Cost-aware routing | Planned |
| 5 | Guardrails: hide personal data, block prompt injection | Planned |
| 6 | Tracing | Planned |
| 7 | Quality scores, checked on every change | Planned |
| 8 | First app connected | Planned |
| 9 | Dashboard and public deployment | Planned |

## Run it yourself

```bash
pip install -r requirements.txt
export GROQ_API_KEY=...            # and/or GEMINI_API_KEY
python -m uvicorn sentinel.main:create_app --factory
python scripts/ask.py "What is an API?"      # in a second terminal
```

More commands: [development guide](docs/development.md).

## Repository layout

```
sentinel/    main.py (web service), router.py (fallback), config.py (settings)
config/      models.yaml: which model answers for which name
scripts/     ask.py: ask a question from the terminal
tests/       run against simulated providers
docs/        customer brief and design decisions
```

## Limitations

- App keys are not checked yet, so don't expose it to the internet.
- Streaming (word-by-word answers) is not supported yet.
- Cooldowns are kept in memory: they reset on restart and are not shared between copies.

Design decision: [own routing core instead of LiteLLM](docs/decisions/0001-own-routing-core.md) ·
Goals: [customer brief](docs/customer-brief.md)
