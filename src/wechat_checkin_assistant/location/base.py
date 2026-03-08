from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping

from ..models import LocationSample


class LocationProvider(ABC):
    def prepare_session(self) -> None:
        """Reserved for providers that need one-time session setup."""

    @abstractmethod
    def get_location(self, context: Mapping[str, str] | None = None) -> LocationSample | None:
        raise NotImplementedError
