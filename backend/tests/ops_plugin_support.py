"""Plugin isolation for Ops Hub unit suites.

In the integrated tree ``engine.load_plugins()`` imports every real plugin (flows, brain, board, digest, gateway...).
A suite that unit-tests ONE workstream registers its own test handlers and counts its own outbox rows, so the other
workstreams' registrations would override those handlers (registry entries are replaced by name) and their effects
would add rows (e.g. flows posting an order card on adopt). Such suites pin the plugin list to their own modules.

The combined graph is covered on purpose by tests/test_ops_integration_registry.py and
tests/test_ops_flows_journey_postgres.py, which load everything.
"""
from __future__ import annotations

from typing import Iterable

from app.services.ops import engine as ops_engine

ALL: tuple[str, ...] = ops_engine.PLUGIN_MODULES
GATEWAY: tuple[str, ...] = ("app.services.ops.telegram.outbox", "app.services.ops.telegram.dispatcher")
BRAIN: tuple[str, ...] = ("app.services.ops.memory", "app.services.ops.brain.agent")


def pin_plugins(modules: Iterable[str]) -> None:
    """Only these plugin modules are loaded by engine.load_plugins() until unpin_plugins()."""
    ops_engine.PLUGIN_MODULES = tuple(modules)
    ops_engine._plugins_loaded = False


def unpin_plugins() -> None:
    ops_engine.PLUGIN_MODULES = ALL
    ops_engine._plugins_loaded = False
