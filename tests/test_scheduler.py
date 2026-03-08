from __future__ import annotations

from datetime import datetime, timedelta, timezone

from wechat_checkin_assistant.config import RulesConfig
from wechat_checkin_assistant.scheduler import PipelineScheduler


UTC8 = timezone(timedelta(hours=8))


def _rules(**kwargs) -> RulesConfig:
    config = RulesConfig(
        target_group="目标群",
        keywords=["签到"],
        schedule_interval_enabled=False,
        schedule_interval_windows=[],
        schedule_point_enabled=False,
    )
    for key, value in kwargs.items():
        setattr(config, key, value)
    return config


def test_interval_mode_runs_every_k_minutes_within_window() -> None:
    scheduler = PipelineScheduler(
        _rules(
            schedule_interval_enabled=True,
            schedule_interval_k_minutes=1,
            schedule_interval_windows=["09:00-09:02"],
        )
    )

    assert scheduler.consume_due_reasons(datetime(2026, 3, 8, 8, 59, 0, tzinfo=UTC8)) == []
    assert scheduler.consume_due_reasons(datetime(2026, 3, 8, 9, 0, 1, tzinfo=UTC8)) == [
        "interval[09:00-09:02]@slot0"
    ]
    assert scheduler.consume_due_reasons(datetime(2026, 3, 8, 9, 0, 40, tzinfo=UTC8)) == []
    assert scheduler.consume_due_reasons(datetime(2026, 3, 8, 9, 1, 0, tzinfo=UTC8)) == [
        "interval[09:00-09:02]@slot1"
    ]
    assert scheduler.consume_due_reasons(datetime(2026, 3, 8, 9, 2, 59, tzinfo=UTC8)) == [
        "interval[09:00-09:02]@slot2"
    ]
    assert scheduler.consume_due_reasons(datetime(2026, 3, 8, 9, 3, 0, tzinfo=UTC8)) == []


def test_point_mode_runs_three_times_with_k1() -> None:
    scheduler = PipelineScheduler(
        _rules(
            schedule_point_enabled=True,
            schedule_point_k_minutes=1,
            schedule_point_times=["10:00"],
        )
    )

    assert scheduler.consume_due_reasons(datetime(2026, 3, 8, 9, 59, 5, tzinfo=UTC8)) == [
        "point[10:00]-1m"
    ]
    assert scheduler.consume_due_reasons(datetime(2026, 3, 8, 10, 0, 5, tzinfo=UTC8)) == [
        "point[10:00]+0m"
    ]
    assert scheduler.consume_due_reasons(datetime(2026, 3, 8, 10, 1, 5, tzinfo=UTC8)) == [
        "point[10:00]+1m"
    ]
    assert scheduler.consume_due_reasons(datetime(2026, 3, 8, 10, 1, 55, tzinfo=UTC8)) == []


def test_both_modes_can_trigger_in_same_minute() -> None:
    scheduler = PipelineScheduler(
        _rules(
            schedule_interval_enabled=True,
            schedule_interval_k_minutes=1,
            schedule_interval_windows=["09:59-10:10"],
            schedule_point_enabled=True,
            schedule_point_k_minutes=1,
            schedule_point_times=["10:00"],
        )
    )

    reasons = scheduler.consume_due_reasons(datetime(2026, 3, 8, 10, 0, 0, tzinfo=UTC8))
    assert len(reasons) == 2
    assert "interval[09:59-10:10]@slot1" in reasons
    assert "point[10:00]+0m" in reasons
