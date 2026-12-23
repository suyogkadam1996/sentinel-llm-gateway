"""The front door: the web service that apps talk to.

It copies the web address and message format of OpenAI's API on purpose. Almost every AI
tool already speaks that format, so an app can use Sentinel by changing two settings
(base_url and api_key) and nothing else.

THE ORDER OF CHECKS for each question:
  1. Which app is this?        no valid key   -> 401
  2. Is the request usable?    unknown model  -> 404
  3. Any budget left today?    all spent      -> 429
  4. Ask the AI (router.py)    nobody answers -> 503
  5. Write it in the call log, then send the answer back
"""

import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated

import httpx
import psycopg
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .config import Settings, load_settings
from .costs import cost_of, count_tokens
from .router import AllProvidersFailed, Router
from .store import App, Call, Store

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
    scheme, _, key = request.headers.get("authorization", "").partition(" ")
    app = None
    if scheme.lower() == "bearer" and key.strip():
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

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await store.open()
        # One shared HTTP client keeps connections open, so each call starts faster.
        async with httpx.AsyncClient(transport=transport) as client:
            app.state.store = store
            app.state.router = Router(settings, client)
            for alias, targets in settings.routes.items():
                log.info("%s: %s", alias, " -> ".join(t.name for t in targets) or "NO API KEY")
            yield
        await store.close()

    app = FastAPI(title="Sentinel", version="0.2.0", lifespan=lifespan)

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
            check_request(body, caller)
            return await answer(body, request, call)
        except Refused as problem:
            call.status, call.outcome = problem.status, problem.code
            raise
        finally:
            # "finally" runs whether the call worked or not, so refused calls are logged too.
            await write_log(call, caller)

    def check_request(body: ChatRequest, caller: App):
        """Checks 2 and 3: refuse before any AI is called."""
        if body.model not in settings.routes:
            known = ", ".join(settings.routes)
            raise Refused(404, "unknown_model", f"Unknown model. Use one of: {known}.")
        if not settings.routes[body.model]:
            raise Refused(503, "no_api_key", "No API key is set for this model.")
        if body.stream:
            raise Refused(400, "stream_not_supported", "Streaming is not supported yet.")
        if caller.spent_today_usd >= caller.daily_budget_usd:
            raise Refused(
                429, "budget_exceeded",
                f"Daily budget of ${caller.daily_budget_usd.normalize():f} is used up. "
                "It starts again at midnight UTC.",
                retry_after=seconds_until_tomorrow(),
            )

    async def answer(body: ChatRequest, request: Request, call: Call) -> JSONResponse:
        """Check 4: ask the AI, and note what happened."""
        started = time.perf_counter()
        try:
            # exclude_unset: pass on only what the app really sent.
            result = await request.app.state.router.complete(
                body.model, body.model_dump(exclude_unset=True)
            )
        except AllProvidersFailed as failure:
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
        call.cost_usd = cost_of(
            settings.prices.get(result.target.name, []),
            datetime.now(timezone.utc).date(), call.input_tokens, call.output_tokens,
        )

        # The answer goes back unchanged. Our own notes travel in headers (labels on the
        # envelope), so apps that don't know Sentinel are not confused by extra fields.
        headers = {
            "x-sentinel-request-id": call.request_id,
            "x-sentinel-answered-by": call.answered_by,
            "x-sentinel-attempts": str(call.attempts),
            "x-sentinel-latency-ms": str(call.latency_ms),
        }
        if call.cost_usd is not None:
            headers["x-sentinel-cost-usd"] = f"{call.cost_usd:.8f}"
        return JSONResponse(result.body, status_code=result.status, headers=headers)

    async def write_log(call: Call, caller: App):
        """Step 5. If saving fails, the app still gets its answer; we only report it."""
        log.info("%s app=%s %s -> %s (%s) %d ms", call.request_id, caller.name, call.outcome,
                 call.answered_by, call.status, call.latency_ms)
        try:
            await store.record(call)
        except psycopg.Error as problem:
            log.error("%s could not be saved in the call log: %s", call.request_id, problem)

    return app
