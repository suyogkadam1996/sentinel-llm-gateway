"""Runs the real Sentinel inside the web app.

Free web hosting starts one program, not two. So instead of calling Sentinel over the internet, the
web app hands requests to it directly in memory (httpx.ASGITransport). Sentinel can't tell the
difference: keys, budgets, protection and logging all work as usual.

Streamlit's code runs step by step, while Sentinel is asynchronous (it does many things at once).
So Sentinel gets its own thread, and run() is the bridge between the two.
"""

import asyncio
import os
import threading
from dataclasses import replace

import httpx

from sentinel.config import Settings, load_settings
from sentinel.demo import PLAYGROUND
from sentinel.main import create_app
from sentinel.store import Store


def without_groq(settings: Settings) -> Settings:
    """For the "break the first AI" button: Groq's answers get a wrong key. Its real servers then
    refuse the call, and the visitor sees the real backup at work."""
    routes = {
        name: [replace(t, api_key="wrong-on-purpose") if t.provider == "groq" else t for t in targets]
        for name, targets in settings.routes.items()
    }
    return replace(settings, routes=routes)


class Gateway:
    def __init__(self, settings: Settings | None = None, transport=None):
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True).start()
        self.settings = settings or load_settings()
        self.run(self._start(transport))

    def run(self, job, timeout: float = 90):
        """Do an asynchronous job in Sentinel's thread and wait for the result."""
        return asyncio.run_coroutine_threadsafe(job, self._loop).result(timeout)

    async def _start(self, transport):
        self.store = Store(os.environ["DATABASE_URL"])
        self._clients, self._running = {}, []
        for name, settings in (("normal", self.settings), ("broken", without_groq(self.settings))):
            app = create_app(settings, Store(os.environ["DATABASE_URL"]), transport)
            # Starts the app as a web server would. We must hold on to "running": Python cleans up
            # what nobody holds, and that would stop the app.
            running = app.router.lifespan_context(app)
            await running.__aenter__()
            self._running.append(running)
            self._clients[name] = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://sentinel")
        await self.store.open()
        self._key = await self.store.new_key(PLAYGROUND)  # lives only in this program's memory
        if self._key is None:
            raise RuntimeError("Run first:  python scripts/setup_database.py --demo")

    def close(self):
        async def stop():
            for client in self._clients.values():
                await client.aclose()
            for running in self._running:
                await running.__aexit__(None, None, None)
            await self.store.close()

        self.run(stop())
        self._loop.call_soon_threadsafe(self._loop.stop)

    def ask(self, question: str, model: str = "auto", broken: bool = False) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._key}"}
        if broken:  # a saved answer would hide the backup we want to show
            headers["x-sentinel-cache"] = "skip"
        return self.run(self._clients["broken" if broken else "normal"].post(
            "/v1/chat/completions", timeout=80, headers=headers,
            json={"model": model, "messages": [{"role": "user", "content": question}]}))
