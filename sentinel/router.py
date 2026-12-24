"""The router: tries each model in order until one answers.

THE THREE IDEAS
  Timeout   Don't wait forever for a silent provider.
  Fallback  If the first model fails, ask the next one.
  Cooldown  If a model just failed, skip it for a while instead of failing again.

This file knows nothing about web pages or apps. It gets a question and returns an answer,
which makes it easy to test on its own.
"""

import logging
import time
from dataclasses import dataclass

import httpx

from .config import Settings, Target
from .tracing import AI, step

log = logging.getLogger("sentinel.router")

# Never skip a model for longer than this, even if the provider asks for more.
MAX_COOLDOWN_SECONDS = 3600


@dataclass
class Attempt:
    """What happened when we tried one model. Used in logs and error messages."""

    target: str
    outcome: str  # "ok", "timeout", "http_429", "cooling_down", ...


@dataclass
class RoutedAnswer:
    """A finished call: the provider's reply and how we got it."""

    status: int
    body: dict
    target: Target
    attempts: list[Attempt]


class AllProvidersFailed(Exception):
    """Every model in the list failed or is being skipped."""

    def __init__(self, attempts: list[Attempt], retry_after: int):
        super().__init__("all providers failed")
        self.attempts = attempts
        self.retry_after = retry_after


class Router:
    def __init__(self, settings: Settings, client: httpx.AsyncClient, clock=time.monotonic):
        self.settings = settings
        self.client = client
        self.clock = clock  # tests pass a pretend clock, so they don't have to wait
        self._skip_until: dict[str, float] = {}  # model name -> time it may be used again

    async def complete(self, alias: str, payload: dict) -> RoutedAnswer:
        """Send one request to the first model that works."""
        attempts: list[Attempt] = []

        for target in self.settings.routes[alias]:
            if self._seconds_left(target) > 0:
                attempts.append(Attempt(target.name, "cooling_down"))
                continue

            try:
                with step(AI + target.name) as note:
                    response = await self._call(target, payload)
                    note(f"HTTP {response.status_code}")
            except httpx.TimeoutException:
                self._fail(target, attempts, "timeout")
                continue
            except httpx.RequestError:  # no connection, DNS problem, dropped line...
                self._fail(target, attempts, "connection_error")
                continue

            body = _read_json(response)

            if response.status_code == 200 and body is not None:
                attempts.append(Attempt(target.name, "ok"))
                log.info("answered by %s after %d attempt(s)", target.name, len(attempts))
                return RoutedAnswer(200, body, target, attempts)

            if _is_callers_mistake(response.status_code, body):
                # The request itself is wrong, so every model would refuse it.
                # Tell the app straight away instead of wasting the backups.
                attempts.append(Attempt(target.name, f"http_{response.status_code}"))
                return RoutedAnswer(response.status_code, body, target, attempts)

            outcome = "bad_reply" if response.status_code == 200 else f"http_{response.status_code}"
            self._fail(target, attempts, outcome, _cooldown_for(response, self.settings))

        waits = [self._seconds_left(t) for t in self.settings.routes[alias]]
        raise AllProvidersFailed(attempts, retry_after=max(1, round(min(waits, default=1))))

    async def _call(self, target: Target, payload: dict) -> httpx.Response:
        """One HTTP call to one provider."""
        return await self.client.post(
            f"{target.base_url}/chat/completions",
            # Copy the app's request, but swap the name ("fast") for the real model.
            json={**payload, "model": target.model,
                  "messages": clean_messages(payload["messages"], target.provider)},
            headers={"Authorization": f"Bearer {target.api_key}"},
            timeout=self.settings.timeout_seconds,
        )

    def _fail(self, target: Target, attempts: list, outcome: str, cooldown: float | None = None):
        """Write down a failure and start the cooldown."""
        if cooldown is None:
            cooldown = self.settings.cooldown_seconds
        self._skip_until[target.name] = self.clock() + cooldown
        attempts.append(Attempt(target.name, outcome))
        log.warning("%s failed (%s), skipping it for %.0fs", target.name, outcome, cooldown)

    def _seconds_left(self, target: Target) -> float:
        return max(0.0, self._skip_until.get(target.name, 0.0) - self.clock())


STANDARD_FIELDS = {"role", "content", "name", "tool_calls", "tool_call_id"}
# Gemini wants a hidden "signature" back with each tool call it made. When another provider made
# the call there is none, and Gemini refuses the conversation. Google documents this value for
# exactly that case.
NO_SIGNATURE = {"google": {"thought_signature": "skip_thought_signature_validator"}}


def clean_messages(messages: list[dict], provider: str) -> list[dict]:
    """Make a conversation that one provider started readable for another one.

    Providers add their own extra fields to answers (Groq: "reasoning", Gemini: "extra_content"),
    and apps send them back with the next question. Another provider may refuse unknown fields.
    """
    cleaned = []
    for message in messages:
        message = {name: value for name, value in message.items() if name in STANDARD_FIELDS}
        if isinstance(message.get("tool_calls"), list) and message["tool_calls"]:
            keep = {"id", "type", "function"} | ({"extra_content"} if provider == "gemini" else set())
            calls = [{k: v for k, v in call.items() if k in keep} for call in message["tool_calls"]]
            # For several calls at once, Gemini signs only the first one.
            if provider == "gemini" and not any(call.get("extra_content") for call in calls):
                calls[0]["extra_content"] = NO_SIGNATURE
            message["tool_calls"] = calls
        cleaned.append(message)
    return cleaned


def _read_json(response: httpx.Response) -> dict | None:
    """The reply as a dictionary, or None if it isn't valid JSON (an HTML error page, say)."""
    try:
        body = response.json()
    except ValueError:
        return None
    if isinstance(body, list) and len(body) == 1:
        body = body[0]  # Gemini puts its errors inside a list; take the error out
    return body if isinstance(body, dict) else None


def _is_callers_mistake(status: int, body: dict | None) -> bool:
    """True when the app sent something wrong, so trying another model won't help.

    Two kinds of 400 are NOT the app's fault, so the backup should be tried:
      - "tool_use_failed": the model wrote a broken tool call (Groq).
      - "API key not valid": our own key is wrong (Gemini sends 400 here, others send 401).
    """
    if status not in (400, 422) or body is None:
        return False
    error = body.get("error")
    if isinstance(error, dict):
        if error.get("code") == "tool_use_failed":
            return False
        if "api key not valid" in str(error.get("message", "")).lower():
            return False
    return True


def _cooldown_for(response: httpx.Response, settings: Settings) -> float:
    """How long to skip a model, depending on why it failed."""
    if response.status_code in (400, 413):
        # This one request was a problem (broken tool call, or too long for this model).
        # The model itself is healthy, so don't skip it for other requests.
        return 0
    if response.status_code == 429:
        # "Too many requests": the provider usually says how many seconds to wait.
        try:
            wait = float(response.headers["retry-after"])
        except (KeyError, ValueError):
            return settings.cooldown_seconds
        return min(max(wait, 0), MAX_COOLDOWN_SECONDS)
    return settings.cooldown_seconds
