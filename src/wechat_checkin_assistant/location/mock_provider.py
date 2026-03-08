from __future__ import annotations

import math
import random
from collections.abc import Mapping

from ..config import LocationConfig
from ..models import LocationSample, utc_now
from .base import LocationProvider


class MockLocationProvider(LocationProvider):
    def __init__(self, config: LocationConfig):
        self._config = config

    def get_location(self, context: Mapping[str, str] | None = None) -> LocationSample:
        lat, lng = self._config.mock_lat, self._config.mock_lng
        if self._config.mock_jitter_m > 0:
            lat, lng = self._apply_jitter(
                lat=lat,
                lng=lng,
                jitter_m=self._config.mock_jitter_m,
            )

        return LocationSample(
            lat=lat,
            lng=lng,
            accuracy_m=self._config.mock_accuracy_m,
            timestamp=utc_now(),
            source="mock",
        )

    @staticmethod
    def _apply_jitter(lat: float, lng: float, jitter_m: float) -> tuple[float, float]:
        delta_lat = random.uniform(-jitter_m, jitter_m) / 111_320.0
        cos_lat = max(math.cos(math.radians(lat)), 0.1)
        delta_lng = random.uniform(-jitter_m, jitter_m) / (111_320.0 * cos_lat)
        return lat + delta_lat, lng + delta_lng
