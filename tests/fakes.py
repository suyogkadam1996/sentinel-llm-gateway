"""A stand-in for the database, so the web tests need no PostgreSQL."""

from decimal import Decimal

from sentinel.store import App, SavedAnswer

APP_KEY = "sk-sentinel-test"


class FakeStore:
    def __init__(self, budget="1", cache_minutes=0, find_error=None, record_error=None,
                 cache_error=None):
        self.budget = Decimal(budget)
        self.find_error, self.record_error = find_error, record_error
        self.cache_minutes, self.cache_error = cache_minutes, cache_error
        self.calls, self.answers = [], {}

    async def open(self): ...
    async def close(self): ...

    async def find_app(self, key):
        if self.find_error:
            raise self.find_error
        spent = sum((c.cost_usd or 0 for c in self.calls), Decimal(0))
        return App(1, "test-app", self.budget, spent, self.cache_minutes) if key == APP_KEY else None

    async def record(self, call):
        if self.record_error:
            raise self.record_error
        self.calls.append(call)

    async def find_answer(self, key) -> SavedAnswer | None:
        if self.cache_error:
            raise self.cache_error
        return self.answers.get(key)

    async def save_answer(self, key, app, saved):
        if self.cache_error:
            raise self.cache_error
        self.answers[key] = saved
