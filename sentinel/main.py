"""The front door: the web service that apps talk to.

It copies the web address and message format of OpenAI's API on purpose. Almost every AI
tool already speaks that format, so an app can use Sentinel by changing two settings
(base_url and api_key) and nothing else.

THE ORDER OF CHECKS for each question:
  1. Which app is this?        no valid key   -> 401
  2. Is the request usable?    unknown model  -> 404
     Hide private details     (privacy.py)
     Known kind of attack?    yes            -> 400  (rules in attacks.py)
     "auto"? Then choose fast or smart now (models.yaml, classify.py)
  3. Is there a saved answer?  yes            -> send it, free of charge
  4. Any budget left today?    all spent      -> 429
  5. Ask the AI (router.py)    nobody answers -> 503
     and, at the same time, the attack detector: attack -> 400, and the answer is thrown away
  6. Save the answer if allowed, write the call log, and send the answer back
     with the private details put back in
"""

import asyncio
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated

import httpx
import psycopg
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .attacks import Detector, broken_rule, check_version, new_text
from .cache import cache_key, may_save, may_use_cache
from .classify import classify
from .config import Settings, load_settings
from .costs import cost_of, count_tokens
from .privacy import Mask, mask_request
from .router import AllProvidersFailed, Router
from .store import App, Call, SavedAnswer, Store
from .tracing import begin, step

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
# httpx logs every call by itself; our own lines already say what matters.
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("sentinel")


class ChatRequest(BaseModel):
    """What an app must send. Pydantic checks it before our code runs."""

    # Keep fields we don't list here (temperature, tools...) and pass them on unchanged.
    model_config = ConfigDict(extra="allow")

    model: str
    messages: list[dict] = Field(min_length=1)
    stream: bool | None = None


class Refused(Exception):
    """Sentinel says no. Raise it anywhere; it becomes an error reply."""

    def __init__(self, status: int, code: str, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.retry_after = retry_after


async def current_app(request: Request) -> App:
    """Check 1: find the app that owns the key in the Authorization header."""
    request.state.trace = begin()  # the clock starts here
    scheme, _, key = request.headers.get("authorization", "").partition(" ")
    app = None
    if scheme.lower() == "bearer" and key.strip():
        with step("find app"):
            app = await request.app.state.store.find_app(key.strip())
    if app is None:
        # The same message for "no key", "wrong key" and "switched off", so a stranger
        # testing keys learns nothing.
        raise Refused(401, "invalid_api_key", "Missing or invalid app key.")
    return app


CurrentApp = Annotated[App, Depends(current_app)]


def seconds_until_tomorrow() -> int:
    now = datetime.now(timezone.utc)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((midnight - now).total_seconds()) + 1


def create_app(settings: Settings | None = None, store=None, transport=None) -> FastAPI:
    """Build the service. Tests pass their own settings, store and pretend internet."""
    settings = settings or load_settings()
    store = store or Store(os.environ["DATABASE_URL"])
    check = check_version(settings.attack_detector, settings.detector_blocks)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await store.open()
        # One shared HTTP client keeps connections open, so each call starts faster.
        async with httpx.AsyncClient(transport=transport) as client:
            app.state.store = store
            app.state.router = Router(settings, client)
            app.state.detector = (
                Detector(settings.attack_detector, client) if settings.attack_detector else None
            )
            for alias, targets in settings.routes.items():
                log.info("%s: %s", alias, " -> ".join(t.name for t in targets) or "NO API KEY")
            yield
        await store.close()

    app = FastAPI(title="Sentinel", version="0.7.0", lifespan=lifespan)

    @app.exception_handler(Refused)
    async def refused(request: Request, problem: Refused) -> JSONResponse:
        """An error in the same shape OpenAI uses, so existing apps understand it."""
        headers = {}
        if hasattr(request.state, "request_id"):
            headers["x-sentinel-request-id"] = request.state.request_id
        if problem.retry_after:
            headers["retry-after"] = str(problem.retry_after)
        body = {"message": problem.message, "type": "sentinel_error", "code": problem.code}
        return JSONResponse({"error": body}, status_code=problem.status, headers=headers)

    @app.exception_handler(psycopg.OperationalError)
    async def database_down(request: Request, problem: psycopg.OperationalError):
        """Without the database we can't check keys, so nobody gets in (we "fail closed")."""
        log.error("database problem: %s", problem)
        return await refused(request, Refused(503, "database_unavailable", "Try again soon.", 5))

    @app.get("/health")
    async def health():
        """Is Sentinel running, and which models can it use? Never shows a key."""
        return {
            "status": "ok" if all(settings.routes.values()) else "missing_api_keys",
            "models": {alias: [t.name for t in ts] for alias, ts in settings.routes.items()},
        }

    @app.get("/v1/models")
    async def models(caller: CurrentApp):
        """The names an app may ask for, in OpenAI's format."""
        names = [alias for alias, targets in settings.routes.items() if targets]
        if settings.auto and names:
            names.insert(0, "auto")
        return {
            "object": "list",
            "data": [{"id": n, "object": "model", "owned_by": "sentinel"} for n in names],
        }

    @app.post("/v1/chat/completions")
    async def chat_completions(body: ChatRequest, request: Request, caller: CurrentApp):
        """The main door: one question in, one answer out, one line in the call log."""
        # A unique number for this call, so it can be found in the log later.
        request_id = f"req_{uuid.uuid4().hex[:12]}"
        request.state.request_id = request_id
        # Starts as "internal_error", so a crash in our own code is never logged as a success.
        call = Call(request_id, caller.id, alias=body.model, status=500, outcome="internal_error")

        try:
            check_request(body)
            # exclude_unset: work only with what the app really sent.
            payload = body.model_dump(exclude_unset=True)
            mask = Mask()
            if caller.hide_private:
                with step("hide private details") as note:
                    payload, mask = mask_request(payload)
                    call.hidden = len(mask)
                    note(f"{call.hidden} hidden")
            text = new_text(payload["messages"]) if caller.block_attacks else ""
            with step("attack rules"):
                reason = broken_rule(text)
            if reason:
                refuse_attack(call, reason)
            if body.model == "auto":
                choose_route(payload, call)

            # The app must have switched saving on, and can still skip it for one question.
            key = None
            wants_fresh = request.headers.get("x-sentinel-cache", "").lower() == "skip"
            if caller.cache_minutes > 0 and may_use_cache(payload) and not wants_fresh:
                models = [t.name for t in settings.routes[payload["model"]]]
                key = cache_key(caller.id, payload, models, check if caller.block_attacks else "off")
                saved = await find_saved(key, call, mask)
                if saved:
                    return saved

            check_budget(caller)  # after the cache: a saved answer costs nothing
            return await ask_ai(payload, request, call, caller, key, mask, text)
        except Refused as problem:
            call.status, call.outcome = problem.status, problem.code
            raise
        finally:
            # "finally" runs whether the call worked or not, so refused calls are logged too.
            trace = request.state.trace
            total = trace.now()
            call.total_ms, call.overhead_ms = round(total), trace.overhead(total)
            call.steps = trace.steps
            await write_log(call, caller)

    def check_request(body: ChatRequest):
        """Check 2: refuse unusable requests before doing any work."""
        names = {body.model} if body.model != "auto" else set(settings.auto.values())
        if not names or not names <= settings.routes.keys():
            known = ", ".join([*(["auto"] if settings.auto else []), *settings.routes])
            raise Refused(404, "unknown_model", f"Unknown model. Use one of: {known}.")
        if not any(settings.routes[name] for name in names):
            raise Refused(503, "no_api_key", "No API key is set for this model.")
        if body.stream:
            raise Refused(400, "stream_not_supported", "Streaming is not supported yet.")

    def refuse_attack(call: Call, reason: str):
        """Say no without saying why: the exact reason would help an attacker try again."""
        call.attack_reason = reason
        log.warning("%s refused as an attack: %s", call.request_id, reason)
        raise Refused(400, "attack_blocked", "This message was refused by a safety check.")

    async def detect(detector: Detector | None, text: str, call: Call) -> bool | None:
        """True = attack, False = fine, or no check wanted, None = the detector can't answer."""
        if detector is None or not text:
            return False
        with step("attack detector") as note:
            found = await detector.check(text)
            note({True: "attack", False: "ok", None: "not available"}[found.attack])
        call.check_cost_usd = cost_today(
            detector.target.name, found.tokens_in, found.tokens_out) or Decimal(0)
        if found.attack and not settings.detector_blocks:
            call.attack_reason = "watching: attack detector"
            log.warning("%s looks like an attack, not refused: watch mode", call.request_id)
        return found.attack

    def choose_route(payload: dict, call: Call):
        """Replace "auto" by "fast" or "smart", and note why."""
        if settings.auto["easy"] == settings.auto["hard"]:  # nothing to choose
            payload["model"] = call.route = settings.auto["easy"]
            call.route_reason = "default"
            return
        with step("easy or hard?") as note:
            verdict = classify(payload["messages"])
            note(verdict.reason)
        easy, hard = settings.auto["easy"], settings.auto["hard"]
        chosen, other = (hard, easy) if verdict.hard else (easy, hard)
        if not settings.routes[chosen]:  # no API key for any of its models
            chosen = other
        payload["model"] = call.route = chosen
        call.route_reason = verdict.reason

    def saved_by_route(call: Call):
        """How much cheaper was this than the strong model? An estimate: the strong model might have
        used more or fewer tokens for the same question."""
        if call.route is None or call.cost_usd is None or call.route == settings.strong:
            return None
        strong = settings.routes.get(settings.strong)
        if not strong:
            return None
        strong_cost = cost_today(strong[0].name, call.input_tokens, call.output_tokens)
        return None if strong_cost is None else strong_cost - call.cost_usd

    def cost_today(model: str, tokens_in: int | None, tokens_out: int | None):
        today = datetime.now(timezone.utc).date()
        return cost_of(settings.prices.get(model, []), today, tokens_in, tokens_out)

    async def find_saved(key: str, call: Call, mask: Mask) -> JSONResponse | None:
        """Check 3: look for the same question in the cache."""
        started = time.perf_counter()
        try:
            with step("find saved answer") as note:
                saved = await store.find_answer(key)
                note("hit" if saved else "miss")
        except psycopg.Error as problem:
            log.error("cache could not be read: %s", problem)
            return None  # the cache is a bonus: without it, just ask the AI
        if saved is None:
            return None
        call.status, call.outcome = 200, "cache_hit"
        call.answered_by = saved.answered_by
        call.cost_usd, call.saved_usd = 0, saved.cost_usd
        call.latency_ms = round((time.perf_counter() - started) * 1000)
        return reply(200, saved.answer, call, mask, cache="hit")

    def check_budget(caller: App):
        """Check 4: stop an app that has used up its money for today."""
        if caller.spent_today_usd >= caller.daily_budget_usd:
            raise Refused(
                429, "budget_exceeded",
                f"Daily budget of ${caller.daily_budget_usd.normalize():f} is used up. "
                "It starts again at midnight UTC.",
                retry_after=seconds_until_tomorrow(),
            )

    async def ask_ai(
        payload: dict, request: Request, call: Call, caller: App, key: str | None,
        mask: Mask, text: str,
    ) -> JSONResponse:
        """Check 5: ask the AI, and note what happened. key is None when we must not save.

        The attack detector works at the same time, so nobody waits for it first. That is safe:
        an answer only leaves Sentinel after the detector has spoken, and an AI can't do
        anything by itself; tools are run by the app, after it gets the answer.
        """
        # An app may skip the detector for a follow-up step about a message that was already
        # checked. The rules above always run, and the skip is visible in the trace.
        detector = request.app.state.detector
        if text and request.headers.get("x-sentinel-attack-check", "").lower() == "skip":
            with step("attack detector") as note:
                note("skipped by the app")
            detector = None
        checking = asyncio.create_task(detect(detector, text, call))
        started = time.perf_counter()
        try:
            result = await request.app.state.router.complete(payload["model"], payload)
        except BaseException as problem:
            checking.cancel()
            if not isinstance(problem, AllProvidersFailed):
                raise
            failure = problem
            call.attempts = len(failure.attempts)
            tried = ", ".join(f"{a.target}: {a.outcome}" for a in failure.attempts)
            log.error("%s failed on every provider (%s)", call.request_id, tried)
            raise Refused(
                503, "all_providers_failed", f"No model could answer ({tried}).",
                retry_after=failure.retry_after,
            )
        finally:
            call.latency_ms = round((time.perf_counter() - started) * 1000)

        call.status = result.status
        call.outcome = "ok" if result.status == 200 else "rejected_by_provider"
        call.answered_by = result.target.name
        call.attempts = len(result.attempts)
        call.input_tokens, call.output_tokens = count_tokens(result.body)
        call.cost_usd = cost_today(result.target.name, call.input_tokens, call.output_tokens)
        call.route_saved_usd = saved_by_route(call)

        found = await checking
        if found and settings.detector_blocks:  # an attack: the answer is not saved and not sent
            refuse_attack(call, "attack detector")
        if found is not False:
            key = None  # suspicious, or nobody could check it: answer, but don't save

        # Saved with [EMAIL_1] still in place, so the cache never holds hidden details.
        if key and may_save(result.status, result.body):
            try:
                with step("save answer"):
                    await store.save_answer(
                        key, caller, SavedAnswer(result.body, call.answered_by, call.cost_usd)
                    )
            except psycopg.Error as problem:
                log.error("%s could not be saved in the cache: %s", call.request_id, problem)

        return reply(result.status, result.body, call, mask, cache="miss" if key else "off")

    def reply(status: int, body: dict, call: Call, mask: Mask, cache: str) -> JSONResponse:
        """Hidden details are put back; nothing else is changed. Our own notes travel in headers (labels on the
        envelope), so apps that don't know Sentinel are not confused by extra fields."""
        headers = {
            "x-sentinel-request-id": call.request_id,
            "x-sentinel-answered-by": call.answered_by,
            "x-sentinel-attempts": str(call.attempts),
            "x-sentinel-latency-ms": str(call.latency_ms),
            "x-sentinel-cache": cache,
            "x-sentinel-hidden": str(call.hidden),
        }
        if call.route:
            headers["x-sentinel-route"] = call.route
            headers["x-sentinel-route-reason"] = call.route_reason
        if call.check_cost_usd:
            headers["x-sentinel-check-cost-usd"] = f"{call.check_cost_usd:.8f}"
        if call.cost_usd is not None:
            headers["x-sentinel-cost-usd"] = f"{call.cost_usd:.8f}"
        return JSONResponse(mask.restore(body), status_code=status, headers=headers)

    async def write_log(call: Call, caller: App):
        """Step 6. If saving fails, the app still gets its answer; we only report it."""
        log.info("%s app=%s %s -> %s (%s) %d ms", call.request_id, caller.name, call.outcome,
                 call.answered_by, call.status, call.latency_ms)
        try:
            await store.record(call)
        except psycopg.Error as problem:
            log.error("%s could not be saved in the call log: %s", call.request_id, problem)

    return app
