# Sentinel

A gateway between a company's apps and its AI models. It keeps apps running when an AI provider fails, hides private details before they leave the company, refuses attacks, and shows what every app costs.

Built for **ShopEase**, a fictional online shop with several AI apps. All customer data and sample traffic are made up; the AI models and measurements are real.

## Try it in 1 minute

**[Open the live demo](https://sentinel-llm-gateway.streamlit.app/)**: no sign-up. If the app is asleep, click the button to wake it up; that can take a minute.

1. Click **Sign in as Maya** (she builds apps), then **Share private details**. Compare what you sent with what the AI saw.
2. Click **Try to attack it**. The message is refused.
3. Type a question, switch on **Break the first AI**, and send it. A backup model answers.
4. **Sign out**, click **Sign in as Leo** (the platform team), and find your attack in the dashboard.

## What it does

- **Keeps apps running:** if a model is busy, silent or broken, the next one answers, even in the middle of a conversation.
- **Hides private details:** emails, phone, card and bank numbers are replaced before the AI sees them, and put back in the answer.
- **Refuses attacks:** free rules catch known tricks, and a second AI checks each new message at the same time as the first one answers.
- **Controls costs:** every app has its own key and daily budget, and exact repeats can come from a cache.
- **Shows every step:** a timeline per request, and a call log that never contains message text.
- **Measures quality:** an exam with a tested AI judge decides which model is good enough.
- **Connects in two settings:** it speaks OpenAI's API format, so an app only changes the address and the key.

## How it works

![Process flow: one question from a customer through the gateway and back, and the platform team's view](docs/images/process-flow.png)

1. A customer asks a question in one of the company's apps. The app sends it to Sentinel with its own key.
2. Sentinel hides private details, refuses known attacks, and looks for a saved answer.
3. If the app has budget left, Sentinel asks the AI. A second AI checks the message for attacks **at the same time**, and the answer is held back until it agrees.
4. The private details are put back, the time and cost are logged, and the customer gets the answer.
5. The platform team sees costs, attacks and speed in the dashboard, and changes a budget, key or model when needed.

## Architecture

![Architecture: people, interfaces, the gateway steps, AI models and data](docs/images/architecture.png)

Apps use the API; the web app runs the same gateway inside itself. One file, [models.yaml](config/models.yaml), decides which model answers for which name. Components, a step-by-step sequence and the security model are in [docs/architecture.md](docs/architecture.md).

## Results

Measured against the targets in the [customer brief](docs/customer-brief.md):

| Metric | Target | Result |
|---|---|---|
| Cost saved, compared with the strong model | ≥ 30% | **33%**, before the cache |
| Quality lost by saving | ≤ 2 points | **none found** (97.5% vs. 97.2%) |
| Private details hidden | ≥ 95% | **92%** (23 of 25; both misses were written in words) |
| Unseen attacks refused | — | **13 of 15**, with 0 of 27 normal questions refused |
| Time added by the gateway | < 50 ms for 95% of requests | 10 ms on the first live request; the dashboard keeps measuring |

The quality exam has 36 questions, so it can show a big difference, not a small one. **152 automated tests** run on every push.

## Key design decisions

- **The cheap model is the default, because we measured it.** Routing hard questions to a stronger model looked sensible, but brought no better answers in our exam, only higher costs. ([ADR 0007](docs/decisions/0007-quality-scores.md))
- **The attack detector was chosen by a test.** A well-known detector flagged 3 of 27 normal questions; a model that follows our own policy flagged none. ([ADR 0005](docs/decisions/0005-privacy-and-attack-protection.md))
- **A small router of our own** instead of LiteLLM, whose releases were compromised twice in 2026: a gateway holds every AI key. ([ADR 0001](docs/decisions/0001-own-routing-core.md))
- **No message text in the logs.** Costs and problems can be followed without it. ([ADR 0002](docs/decisions/0002-app-keys-and-budgets.md))
- **The cache is off until an app switches it on,** and a stricter attack check makes old answers unused. ([ADR 0003](docs/decisions/0003-exact-answer-cache.md))
- **Changing a model without a new exam fails the build.** ([ADR 0007](docs/decisions/0007-quality-scores.md))

All eight decision records, with their trade-offs, are in [docs/decisions](docs/decisions).

## Tech stack

Python 3.12 · FastAPI · PostgreSQL · Streamlit · Groq and Google Gemini · GitHub Actions · Neon and Streamlit Community Cloud

## Run it yourself

Open the repository in GitHub Codespaces and add `GROQ_API_KEY` or `GEMINI_API_KEY` as a secret. Then:

```bash
python scripts/setup_database.py --demo
streamlit run ui/app.py
```

The API service, all commands and how to connect an app: [docs/development.md](docs/development.md).

## Repository layout

```
sentinel/    the gateway: routing, privacy, attacks, cache, costs, tracing, quality
ui/          the web app
config/      models.yaml: models, prices and the attack detector
db/          database tables
data/        labelled test cases and exam results
scripts/     manage apps, cost report, timelines, measurements
tests/       simulated AI providers, real PostgreSQL
docs/        architecture, development guide, customer brief, decisions
```

## Limitations

- Names and street addresses are not hidden, and no attack filter catches everything.
- The attack check is a second AI call; for short questions it can cost more than the answer.
- The public demo has no API address, so other apps can't use it. [SupportPilot](https://github.com/suyogkadam1996/supportpilot) connects to a Sentinel that runs beside it.
- Word-by-word answers (streaming) are not supported yet.
