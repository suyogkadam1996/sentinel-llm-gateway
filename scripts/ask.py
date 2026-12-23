"""Ask Sentinel one question from the terminal.

    python scripts/ask.py "What is an API?"
    python scripts/ask.py --model smart "Explain caching with an example"

It uses OpenAI's normal library. The only unusual line is base_url, which points to
Sentinel instead of OpenAI. That one line is all an app needs to change.
"""

import argparse
import os
import sys

import openai

parser = argparse.ArgumentParser(description="Ask Sentinel one question.")
parser.add_argument("question")
parser.add_argument("--model", default="fast", help="fast or smart")
args = parser.parse_args()

client = openai.OpenAI(
    base_url=os.environ.get("SENTINEL_URL", "http://localhost:8000/v1"),
    api_key="not-checked-yet",  # app keys are not checked in this version
    max_retries=0,              # Sentinel already handles retries
    timeout=90,
)

try:
    # with_raw_response also gives us the headers, where Sentinel writes its notes.
    raw = client.chat.completions.with_raw_response.create(
        model=args.model,
        messages=[{"role": "user", "content": args.question}],
    )
except openai.APIConnectionError:
    sys.exit("Can't reach Sentinel. Is it running?  python -m uvicorn sentinel.main:create_app --factory")
except openai.APIStatusError as problem:
    sys.exit(f"Sentinel said no ({problem.status_code}): {problem.message}")

answer = raw.parse()
print(f"\n{answer.choices[0].message.content}\n")
print(f"[answered by]  {raw.headers['x-sentinel-answered-by']}")
print(f"[attempts]     {raw.headers['x-sentinel-attempts']}")
print(f"[time]         {raw.headers['x-sentinel-latency-ms']} ms")
if answer.usage:
    print(f"[tokens]       {answer.usage.prompt_tokens} in, {answer.usage.completion_tokens} out")
