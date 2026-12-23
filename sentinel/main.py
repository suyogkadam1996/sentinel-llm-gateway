"""The front door: the web service that apps talk to.

It copies the web address and message format of OpenAI's API on purpose. Almost every AI
tool already speaks that format, so an app can use Sentinel by changing one setting
(base_url) and nothing else.
"""

import logging
import time
import uuid
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .config import Settings, load_settings
from .router import AllProvidersFailed, Router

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


def error(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    """An error in the same shape OpenAI uses, so existing apps understand it."""
    body = {"error": {"message": message, "type": "sentinel_error", "code": code}}
    return JSONResponse(body, status_code=status, headers=headers)


def create_app(settings: Settings | None = None, transport=None) -> FastAPI:
    """Build the service. Tests pass their own settings and a pretend internet (transport)."""
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # One shared HTTP client keeps connections open, so each call starts faster.
        async with httpx.AsyncClient(transport=transport) as client:
            app.state.router = Router(settings, client)
            for alias, targets in settings.routes.items():
                log.info("%s: %s", alias, " -> ".join(t.name for t in targets) or "NO API KEY")
            yield

    app = FastAPI(title="Sentinel", version="0.1.0", lifespan=lifespan)

    @app.get("/health")
    async def health():
        """Is Sentinel running, and which models can it use? Never shows a key."""
        return {
            "status": "ok" if all(settings.routes.values()) else "missing_api_keys",
            "models": {alias: [t.name for t in ts] for alias, ts in settings.routes.items()},
        }

    @app.get("/v1/models")
    async def models():
        """The names an app may ask for, in OpenAI's format."""
        names = [alias for alias, targets in settings.routes.items() if targets]
        return {
            "object": "list",
            "data": [{"id": n, "object": "model", "owned_by": "sentinel"} for n in names],
        }

    @app.post("/v1/chat/completions")
    async def chat_completions(body: ChatRequest, request: Request):
        """The main door: one question in, one answer out."""
        # A unique number for this call, so it can be found in the logs later.
        request_id = f"req_{uuid.uuid4().hex[:12]}"
        headers = {"x-sentinel-request-id": request_id}

        if body.model not in settings.routes:
            known = ", ".join(settings.routes)
            return error(404, "unknown_model", f"Unknown model. Use one of: {known}.", headers)
        if not settings.routes[body.model]:
            return error(503, "no_api_key", "No API key is set for this model.", headers)
        if body.stream:
            return error(400, "stream_not_supported", "Streaming is not supported yet.", headers)

        started = time.perf_counter()
        try:
            # exclude_unset: pass on only what the app really sent.
            answer = await request.app.state.router.complete(
                body.model, body.model_dump(exclude_unset=True)
            )
        except AllProvidersFailed as failure:
            tried = ", ".join(f"{a.target}: {a.outcome}" for a in failure.attempts)
            log.error("%s failed on every provider (%s)", request_id, tried)
            headers["retry-after"] = str(failure.retry_after)
            return error(503, "all_providers_failed", f"No model could answer ({tried}).", headers)

        elapsed_ms = round((time.perf_counter() - started) * 1000)
        # The answer goes back unchanged. Our own notes travel in headers (labels on the
        # envelope), so apps that don't know Sentinel are not confused by extra fields.
        headers["x-sentinel-answered-by"] = answer.target.name
        headers["x-sentinel-attempts"] = str(len(answer.attempts))
        headers["x-sentinel-latency-ms"] = str(elapsed_ms)
        log.info("%s %s -> %s in %d ms", request_id, body.model, answer.target.name, elapsed_ms)
        return JSONResponse(answer.body, status_code=answer.status, headers=headers)

    return app
