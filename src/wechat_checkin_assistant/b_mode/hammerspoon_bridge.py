from __future__ import annotations

import logging
import shutil

from ..models import HitEvent
from .feature_flags import BModeFeatureFlags


class HammerspoonBridge:
    def __init__(self, flags: BModeFeatureFlags):
        self._flags = flags
        self._logger = logging.getLogger("wechat_checkin_assistant.b_mode")
        self._hs_available = shutil.which("hs") is not None

    @property
    def available(self) -> bool:
        return self._hs_available

    def start(self) -> None:
        if not self._flags.b_mode_enabled:
            return

        if not self._hs_available:
            self._logger.warning("B mode enabled but Hammerspoon is not installed; falling back")
            return

        self._logger.info("B mode skeleton started (watcher/click/prefill not implemented)")

    def on_hit(self, event: HitEvent) -> None:
        if not self._flags.b_mode_enabled or not self._hs_available:
            return
        self._logger.info("B mode placeholder received hit: %s", event.digest)
