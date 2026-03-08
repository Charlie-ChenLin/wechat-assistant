from __future__ import annotations

from ..config import LocationConfig
from .base import LocationProvider
from .command_bridge_provider import CommandBridgeLocationProvider
from .mock_provider import MockLocationProvider
from .null_provider import NullLocationProvider


def build_location_provider(config: LocationConfig) -> LocationProvider:
    if config.mode == "mock":
        return MockLocationProvider(config)
    if config.mode == "command_bridge":
        return CommandBridgeLocationProvider()
    return NullLocationProvider()


__all__ = [
    "LocationProvider",
    "build_location_provider",
    "CommandBridgeLocationProvider",
    "MockLocationProvider",
    "NullLocationProvider",
]
