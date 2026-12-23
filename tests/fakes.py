"""A stand-in for the database, so the web tests need no PostgreSQL."""

from decimal import Decimal

from sentinel.store import App

APP_KEY = "sk-sentinel-test"


class FakeStore:
    def __init__(self, budget="1", find_error=None, record_error=None):
        self.budget = Decimal(budget)
        self.find_error, self.record_error = find_error, record_error
        self.calls = []

    async def open(self): ...
    async def close(self): ...

    async def find_app(self, key):
        if self.find_error:
            raise self.find_error
        spent = sum((c.cost_usd or 0 for c in self.calls), Decimal(0))
        return App(1, "test-app", self.budget, spent) if key == APP_KEY else None

    async def record(self, call):
        if self.record_error:
            raise self.record_error
        self.calls.append(call)
