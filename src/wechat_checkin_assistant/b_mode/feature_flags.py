from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class BModeFeatureFlags:
    b_mode_enabled: bool = False
    watcher_enabled: bool = False
    click_flow_enabled: bool = False
    prefill_enabled: bool = False


    @classmethod
    def from_mapping(cls, payload: dict[str, bool]) -> "BModeFeatureFlags":
        return cls(
            b_mode_enabled=bool(payload.get("b_mode_enabled", False)),
            watcher_enabled=bool(payload.get("watcher_enabled", False)),
            click_flow_enabled=bool(payload.get("click_flow_enabled", False)),
            prefill_enabled=bool(payload.get("prefill_enabled", False)),
        )
