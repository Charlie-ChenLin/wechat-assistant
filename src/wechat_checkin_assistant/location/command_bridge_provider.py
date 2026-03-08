from __future__ import annotations

import logging
from collections.abc import Mapping

from ..models import LocationSample
from .base import LocationProvider


class CommandBridgeLocationProvider(LocationProvider):
    """Interface placeholder for future external location providers.

    This provider intentionally does not execute any virtual-location flow.
    It exists so future integrations can plug in via a command bridge.
    """

    def __init__(self) -> None:
        self._logger = logging.getLogger("wechat_checkin_assistant.location")

    def get_location(self, context: Mapping[str, str] | None = None) -> LocationSample | None:
        self._logger.info("command_bridge provider is not implemented; returning no location")
        return None
