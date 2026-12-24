"""Reads the routing table (config/models.yaml) and the API keys.

WHY A SEPARATE FILE: settings change more often than code. Everything that can change
(models, order, time limits) is read here once, when Sentinel starts.
"""

import os
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import yaml

from .costs import Price

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "models.yaml"


@dataclass(frozen=True)  # frozen = cannot be changed by accident after it is created
class Target:
    """One real model at one provider, ready to be called."""

    provider: str
    model: str
    base_url: str
    # repr=False keeps the key out of printed objects, so it can't end up in a log.
    api_key: str = field(repr=False)

    @property
    def name(self) -> str:
        return f"{self.provider}/{self.model}"


@dataclass(frozen=True)
class Settings:
    routes: dict[str, list[Target]]  # "fast" -> [first choice, backup, ...]
    timeout_seconds: float = 20.0    # stop waiting for a silent provider after this
    cooldown_seconds: float = 60.0   # how long to skip a provider that just failed
    prices: dict[str, list[Price]] = field(default_factory=dict)  # model name -> its prices
    auto: dict[str, str] = field(default_factory=dict)  # {"easy": "fast", "hard": "smart"}
    attack_detector: Target | None = None  # the small AI that scores attacks, if there is one
    block_above: float = 0.5               # a score this high counts as an attack
    detector_blocks: bool = False          # False = only write it in the call log


def load_settings(path: Path = DEFAULT_CONFIG, env=os.environ) -> Settings:
    """Combine the routing table with the keys found in the environment."""
    raw = yaml.safe_load(path.read_text())

    # Step 1: find the key of each provider.
    keys = {}
    for provider, details in raw["providers"].items():
        found = [env[name].strip() for name in details["key_env"] if env.get(name, "").strip()]
        if found:
            keys[provider] = found[0]

    def target(choice: dict) -> Target:
        provider = choice["provider"]
        base_url = raw["providers"][provider]["base_url"].rstrip("/")
        return Target(provider, choice["model"], base_url, keys[provider])

    # Step 2: build the list of models for each name, skipping providers without a key.
    # With only one key, Sentinel still works; it just has fewer backups.
    routes = {
        alias: [target(choice) for choice in choices if choice["provider"] in keys]
        for alias, choices in raw["models"].items()
    }
    detector = raw.get("attack_detector")

    # Step 3: read the price list. str() first, so 0.17 stays exactly 0.17 (see costs.py).
    prices = {
        model: [
            Price(start=p["from"], input=Decimal(str(p["input"])), output=Decimal(str(p["output"])))
            for p in entries
        ]
        for model, entries in raw.get("prices", {}).items()
    }

    return Settings(
        routes=routes,
        prices=prices,
        auto=raw.get("auto", {}),
        attack_detector=target(detector) if detector and detector["provider"] in keys else None,
        block_above=float(detector["block_above"]) if detector else 0.5,
        detector_blocks=bool(detector) and detector.get("mode") == "block",
        timeout_seconds=float(env.get("SENTINEL_TIMEOUT_SECONDS", 20)),
        cooldown_seconds=float(env.get("SENTINEL_COOLDOWN_SECONDS", 60)),
    )
