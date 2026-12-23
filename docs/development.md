# Development

## Set up

Open the repository in GitHub Codespaces. `.devcontainer/` installs Python 3.12, the libraries
and PostgreSQL. Add at least one of these as a Codespaces secret:

| Secret | Provider |
|---|---|
| `GROQ_API_KEY` | Groq |
| `GEMINI_API_KEY` or `LLM_API_KEY` | Gemini |

## Commands

```bash
python -m pytest                                          # tests (no API key needed)
python -m uvicorn sentinel.main:create_app --factory      # start Sentinel on port 8000
python scripts/ask.py "What is an API?"                   # ask, from a second terminal
```

Simulate a provider problem by starting Sentinel with a wrong key:

```bash
GROQ_API_KEY=wrong python -m uvicorn sentinel.main:create_app --factory
```

## Endpoints

| Address | What it does |
|---|---|
| `POST /v1/chat/completions` | Ask a question (OpenAI format) |
| `GET /v1/models` | List the model names an app may use |
| `GET /health` | Show whether Sentinel runs and which models have a key |

Every answer carries `x-sentinel-answered-by`, `x-sentinel-attempts`, `x-sentinel-latency-ms`
and `x-sentinel-request-id` headers.

## Optional settings

| Variable | Default | Meaning |
|---|---|---|
| `SENTINEL_TIMEOUT_SECONDS` | 20 | Stop waiting for a silent provider |
| `SENTINEL_COOLDOWN_SECONDS` | 60 | Skip a failed model for this long |
