from __future__ import annotations

from collections.abc import Mapping

from ..models import LocationSample
from .base import LocationProvider


class NullLocationProvider(LocationProvider):
    def get_location(self, context: Mapping[str, str] | None = None) -> LocationSample | None:
        return None
