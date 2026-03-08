from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass(slots=True)
class MessageSnapshot:
    group_name: str
    message_text: str
    message_id_hint: str
    seen_at: datetime

    @classmethod
    def from_mapping(cls, payload: dict[str, Any]) -> "MessageSnapshot":
        seen_at_raw = payload.get("seen_at")
        if isinstance(seen_at_raw, str):
            seen_at = datetime.fromisoformat(seen_at_raw)
            if seen_at.tzinfo is None:
                seen_at = seen_at.replace(tzinfo=timezone.utc)
        else:
            seen_at = datetime.now(timezone.utc)
        return cls(
            group_name=str(payload.get("group_name", "")).strip(),
            message_text=str(payload.get("message_text", "")).strip(),
            message_id_hint=str(payload.get("message_id_hint", "")).strip(),
            seen_at=seen_at,
        )


@dataclass(slots=True)
class HitEvent:
    rule_id: str
    group_name: str
    digest: str
    hit_at: datetime
    raw_text: str
    message_id_hint: str


@dataclass(slots=True)
class LocationSample:
    lat: float
    lng: float
    accuracy_m: float
    timestamp: datetime
    source: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
