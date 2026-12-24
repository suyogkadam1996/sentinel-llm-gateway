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
python scripts/setup_database.py                          # create or update the tables
python scripts/apps.py create my-app --budget 0.50        # new app; shows its key once
export SENTINEL_API_KEY=...                               # the key from the line above
python -m uvicorn sentinel.main:create_app --factory      # start Sentinel on port 8000
python scripts/ask.py "What is an API?"                   # ask, from a second terminal
python scripts/trace.py                                   # newest requests, and the time Sentinel adds
python scripts/trace.py req_...                           # every step of one request
python scripts/setup_database.py --demo                   # demo accounts and sample traffic
streamlit run ui/app.py                                   # the web app on port 8501
python scripts/usage.py                                   # calls and cost per app, today
python scripts/eval_routing.py                            # how well "auto" chooses (no AI calls)
python scripts/eval_protection.py                         # how well the guardrails work (no AI calls)
python scripts/eval_protection.py --detector              # the same with the attack detector (20 minutes)
python scripts/eval_quality.py                            # score the answers of the models (25 minutes)
python scripts/eval_quality.py --report                   # show the last scores
python -m pytest                                          # tests (need PostgreSQL, no AI keys)
```

Other app commands: `apps.py cache my-app 60` (save answers for 60 minutes, 0 = off),
`apps.py protect my-app privacy off`, `apps.py protect my-app attacks off`,
`apps.py budget my-app 1.00`, `apps.py disable my-app`, `apps.py enable my-app`.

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
and `x-sentinel-request-id` headers, plus `x-sentinel-cost-usd` when the cost is known
and `x-sentinel-check-cost-usd` for the attack check.

For `auto` requests, `x-sentinel-route` and `x-sentinel-route-reason` show the choice and why.

`x-sentinel-hidden` is the number of private details that were hidden from the AI.

`x-sentinel-cache` is `hit` (saved answer), `miss` (new answer) or `off` (not allowed for this
request). Send `x-sentinel-cache: skip` to get a new answer.

All addresses except `/health` need an app key: `Authorization: Bearer sk-sentinel-...`

## Connect an app

Any app that uses OpenAI's library needs two settings:

```python
client = openai.OpenAI(base_url="http://localhost:8000/v1", api_key="sk-sentinel-...", max_retries=0)
client.chat.completions.create(model="auto", messages=[...])
```

- **Don't fall back to an AI provider directly** when Sentinel refuses (400 `attack_blocked`,
  429 `budget_exceeded`). That would go around the protection.
- **Wait longer than Sentinel does:** with one silent provider, an answer can take over 20 seconds.
- **Several AI calls about one message?** Send `x-sentinel-attack-check: skip` with the later ones,
  so the detector checks the message once. The rules always run.

## Error codes

| Status | Code | Meaning |
|---|---|---|
| 401 | `invalid_api_key` | App key missing, wrong or disabled |
| 400 | `attack_blocked` | Refused by a safety check; the reason is in the call log |
| 404 | `unknown_model` | Use a name from `config/models.yaml` |
| 429 | `budget_exceeded` | Daily budget used up; `retry-after` says how long to wait |
| 503 | `all_providers_failed` | Every model failed; `retry-after` says when to try again |
| 503 | `database_unavailable` | Keys can't be checked right now |

## Optional settings

| Variable | Default | Meaning |
|---|---|---|
| `SENTINEL_TIMEOUT_SECONDS` | 20 | Stop waiting for a silent provider |
| `SENTINEL_COOLDOWN_SECONDS` | 60 | Skip a failed model for this long |

## Deploy (free plans)

The public demo runs on Streamlit Community Cloud with a Neon PostgreSQL database.

1. Create a Neon project and copy its connection string (without connection pooling).
2. Run `python scripts/setup_database.py --demo --cloud`. It asks for the string without showing it.
3. On Streamlit Community Cloud, deploy this repository with `ui/app.py` as the main file and Python 3.12.
   Add the secrets `DATABASE_URL`, `GROQ_API_KEY` and `LLM_API_KEY`.

Every push to `main` updates the app.

## Diagrams

`python docs/images/source/make_diagrams.py` draws both README diagrams as SVG.
