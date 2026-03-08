from __future__ import annotations

from datetime import datetime, timedelta, timezone

from wechat_checkin_assistant.config import RulesConfig
from wechat_checkin_assistant.models import MessageSnapshot
from wechat_checkin_assistant.rules import RuleEngine


def _msg(group: str, text: str, seq: int) -> MessageSnapshot:
    base = datetime.now(timezone.utc)
    return MessageSnapshot(
        group_name=group,
        message_text=text,
        message_id_hint=f"id-{seq}",
        seen_at=base + timedelta(seconds=seq),
    )


def test_find_hit_by_keyword() -> None:
    config = RulesConfig(
        target_group="目标群",
        keywords=["签到", "打卡"],
        regex_patterns=[],
    )
    engine = RuleEngine(config)
    messages = [
        _msg("其他群", "签到开始", 1),
        _msg("目标群", "今天开始签到", 2),
    ]

    match = engine.find_hit(messages)

    assert match is not None
    assert match.event.group_name == "目标群"
    assert "keyword" in match.matched_by


def test_find_hit_by_regex() -> None:
    config = RulesConfig(
        target_group="目标群",
        keywords=["打卡"],
        regex_patterns=[r"签到.*开始"],
    )
    engine = RuleEngine(config)
    messages = [_msg("目标群", "第 1 轮签到已经开始", 1)]

    match = engine.find_hit(messages)

    assert match is not None
    assert match.matched_by.startswith("regex:")


def test_find_hit_ignores_message_outside_recent_window() -> None:
    config = RulesConfig(
        target_group="目标群",
        keywords=["签到"],
        regex_patterns=[],
        sign_check_window_minutes=3,
    )
    engine = RuleEngine(config)
    old_message = MessageSnapshot(
        group_name="目标群",
        message_text="请签到",
        message_id_hint="id-old",
        seen_at=datetime.now(timezone.utc) - timedelta(minutes=10),
    )

    match = engine.find_hit([old_message])
    assert match is None
