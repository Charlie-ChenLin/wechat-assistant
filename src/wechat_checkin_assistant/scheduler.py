from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time as dtime, timedelta
import re

from .config import RulesConfig


_HHMM_PATTERN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


@dataclass(frozen=True, slots=True)
class IntervalWindow:
    raw: str
    start_minute: int
    end_minute: int

    @property
    def cross_midnight(self) -> bool:
        return self.start_minute > self.end_minute


def parse_hhmm_to_minute(value: str) -> int:
    text = value.strip()
    matched = _HHMM_PATTERN.fullmatch(text)
    if not matched:
        raise ValueError(f"invalid HH:MM time: {value}")
    return int(matched.group(1)) * 60 + int(matched.group(2))


def parse_interval_window(value: str) -> IntervalWindow:
    text = value.strip()
    parts = [item.strip() for item in text.split("-", 1)]
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError(f"invalid interval window format, expected HH:MM-HH:MM: {value}")

    start_minute = parse_hhmm_to_minute(parts[0])
    end_minute = parse_hhmm_to_minute(parts[1])
    if start_minute == end_minute:
        raise ValueError(f"interval window start and end cannot be equal: {value}")

    return IntervalWindow(raw=text, start_minute=start_minute, end_minute=end_minute)


class PipelineScheduler:
    def __init__(self, rules: RulesConfig):
        self._interval_enabled = rules.schedule_interval_enabled
        self._interval_k_minutes = rules.schedule_interval_k_minutes
        self._interval_windows = [parse_interval_window(raw) for raw in rules.schedule_interval_windows]

        self._point_enabled = rules.schedule_point_enabled
        self._point_k_minutes = rules.schedule_point_k_minutes
        self._point_times = [parse_hhmm_to_minute(raw) for raw in rules.schedule_point_times]
        self._point_time_raw = [raw.strip() for raw in rules.schedule_point_times]

        self._fired_keys: dict[str, datetime] = {}

    @property
    def enabled(self) -> bool:
        return self._interval_enabled or self._point_enabled

    @property
    def interval_enabled(self) -> bool:
        return self._interval_enabled

    @property
    def point_enabled(self) -> bool:
        return self._point_enabled

    def consume_due_reasons(self, now: datetime | None = None) -> list[str]:
        if not self.enabled:
            return []

        local_now = now or datetime.now().astimezone()
        minute_now = local_now.replace(second=0, microsecond=0)

        reasons: list[str] = []
        if self._interval_enabled:
            reasons.extend(self._consume_interval_due(minute_now))
        if self._point_enabled:
            reasons.extend(self._consume_point_due(minute_now))

        self._prune_keys(minute_now=minute_now)
        return reasons

    def _consume_interval_due(self, minute_now: datetime) -> list[str]:
        reasons: list[str] = []
        now_minute_of_day = minute_now.hour * 60 + minute_now.minute

        for index, window in enumerate(self._interval_windows):
            in_window, anchor_date, offset_minutes = self._resolve_window(
                window=window,
                now_minute_of_day=now_minute_of_day,
                minute_now=minute_now,
            )
            if not in_window:
                continue

            slot = offset_minutes // self._interval_k_minutes
            key = f"interval|{anchor_date.isoformat()}|{index}|{slot}"
            if key in self._fired_keys:
                continue

            self._fired_keys[key] = minute_now
            reasons.append(f"interval[{window.raw}]@slot{slot}")

        return reasons

    def _consume_point_due(self, minute_now: datetime) -> list[str]:
        reasons: list[str] = []
        k_minutes = self._point_k_minutes

        for index, point_minute in enumerate(self._point_times):
            base_today = minute_now.replace(
                hour=point_minute // 60,
                minute=point_minute % 60,
                second=0,
                microsecond=0,
            )

            for day_shift in (-1, 0, 1):
                base_point = base_today + timedelta(days=day_shift)
                for offset in (-k_minutes, 0, k_minutes):
                    scheduled = base_point + timedelta(minutes=offset)
                    if scheduled != minute_now:
                        continue

                    key = f"point|{index}|{scheduled.isoformat(timespec='minutes')}"
                    if key in self._fired_keys:
                        continue

                    self._fired_keys[key] = minute_now
                    reasons.append(f"point[{self._point_time_raw[index]}]{offset:+d}m")

        return reasons

    @staticmethod
    def _resolve_window(
        window: IntervalWindow,
        now_minute_of_day: int,
        minute_now: datetime,
    ) -> tuple[bool, date, int]:
        if not window.cross_midnight:
            if now_minute_of_day < window.start_minute or now_minute_of_day > window.end_minute:
                return False, minute_now.date(), 0
            return True, minute_now.date(), now_minute_of_day - window.start_minute

        if now_minute_of_day >= window.start_minute:
            return True, minute_now.date(), now_minute_of_day - window.start_minute

        if now_minute_of_day <= window.end_minute:
            anchor_date = (minute_now - timedelta(days=1)).date()
            offset = now_minute_of_day + (24 * 60) - window.start_minute
            return True, anchor_date, offset

        return False, minute_now.date(), 0

    def _prune_keys(self, minute_now: datetime) -> None:
        cutoff = minute_now - timedelta(days=2)
        expired = [key for key, fired_at in self._fired_keys.items() if fired_at < cutoff]
        for key in expired:
            del self._fired_keys[key]
