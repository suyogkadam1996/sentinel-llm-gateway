# Customer brief: ShopEase platform team

ShopEase is a fictional online kitchenware store. All data in this project is made up.

## The customer

ShopEase started with one AI app, a customer support assistant. Now sales, HR and finance
each want their own. The platform team (four engineers) has to keep all of them running.

## The problem

Every app talks to the AI providers directly, so:

1. **Nobody knows who spends what.** There is one bill and no split per app.
2. **One busy provider breaks every app.** Each team has to write its own backup logic.
3. **API keys are copied everywhere.** Changing one key means changing every app.
4. **Customer details leave the company.** Emails and phone numbers go to outside providers.
5. **Nobody notices when answers get worse** after a change of model or prompt.

## What they asked for

One service between the apps and the AI models. Apps change one setting and get backups,
cost limits, privacy protection and quality checks without writing them again.

## How we measure success

| Goal | Target |
|---|---|
| Requests answered while the first provider is down | at least 99% |
| Extra delay added by the gateway (without the AI's own time) | under 50 ms for 95% of requests |
| Cost saved by caching and routing on the test workload | at least 30% |
| Quality lost because of those savings | at most 2 percentage points |
| Test emails, phone numbers and card numbers hidden before leaving | at least 95% |
| Requests recorded with app, model, tokens and cost | 100% |

## Limits

- Free services only, and made-up data only.
- Free AI plans allow few requests a day, so saving calls matters from the first day.

## Not included

Training models, hosting models, and a billing system.
