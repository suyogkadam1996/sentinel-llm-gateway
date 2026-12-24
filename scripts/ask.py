"""Ask Sentinel one question from the terminal.

    python scripts/ask.py "What is an API?"
    python scripts/ask.py --model smart "Explain caching with an example"

Without --model it uses "auto": Sentinel chooses a cheap or a strong AI by itself.

It uses OpenAI's normal library. The only unusual line is base_url, which points to
Sentinel instead of OpenAI. That one line is all an app needs to change.
"""

import argparse
import os
import sys

import openai

parser = argparse.ArgumentParser(description="Ask Sentinel one question.")
parser.add_argument("question")
parser.add_argument("--model", default="auto", help="auto, fast or smart")
parser.add_argument("--fresh", action="store_true", help="don't use a saved answer")
args = parser.parse_args()

app_key = os.environ.get("SENTINEL_API_KEY")
if not app_key:
    sys.exit("No app key. Create one:  python scripts/apps.py create my-app")

client = openai.OpenAI(
    base_url=os.environ.get("SENTINEL_URL", "http://localhost:8000/v1"),
    api_key=app_key,            # says WHICH APP is asking; this is not a Groq or Gemini key
    max_retries=0,              # Sentinel already handles retries
    timeout=90,
)

try:
    # with_raw_response also gives us the headers, where Sentinel writes its notes.
    raw = client.chat.completions.with_raw_response.create(
        model=args.model,
        messages=[{"role": "user", "content": args.question}],
        extra_headers={"x-sentinel-cache": "skip"} if args.fresh else {},
    )
except openai.APIConnectionError:
    sys.exit("Can't reach Sentinel. Is it running?  python -m uvicorn sentinel.main:create_app --factory")
except openai.APIStatusError as problem:
    sys.exit(f"Sentinel said no ({problem.status_code}): {problem.message}")

answer = raw.parse()
print(f"\n{answer.choices[0].message.content}\n")
from_cache = raw.headers["x-sentinel-cache"] == "hit"
print(f"[answered by]  {raw.headers['x-sentinel-answered-by']}{' (saved answer)' if from_cache else ''}")
if "x-sentinel-route" in raw.headers:
    print(f"[auto chose]   {raw.headers['x-sentinel-route']} ({raw.headers['x-sentinel-route-reason']})")
print(f"[cache]        {raw.headers['x-sentinel-cache']}")
if raw.headers["x-sentinel-hidden"] != "0":
    print(f"[hidden]       {raw.headers['x-sentinel-hidden']} private detail(s) the AI did not see")
print(f"[attempts]     {raw.headers['x-sentinel-attempts']}")
print(f"[time]         {raw.headers['x-sentinel-latency-ms']} ms")
if answer.usage and not from_cache:
    print(f"[tokens]       {answer.usage.prompt_tokens} in, {answer.usage.completion_tokens} out")
if "x-sentinel-cost-usd" in raw.headers:
    print(f"[cost]         ${raw.headers['x-sentinel-cost-usd']} (paid-plan price)")
if "x-sentinel-check-cost-usd" in raw.headers:
    print(f"[attack check] ${raw.headers['x-sentinel-check-cost-usd']}")
print(f"[see steps]    python scripts/trace.py {raw.headers['x-sentinel-request-id']}")
