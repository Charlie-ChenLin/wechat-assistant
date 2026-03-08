from __future__ import annotations

from datetime import datetime, timezone

from wechat_checkin_assistant.database import StateStore
from wechat_checkin_assistant.models import HitEvent


def test_seen_recent_hit_window(tmp_path) -> None:
    db_path = tmp_path / "state.sqlite"
    store = StateStore(db_path)

    event = HitEvent(
        rule_id="keyword:签到",
        group_name="目标群",
        digest="digest-1",
        hit_at=datetime(2026, 3, 8, 0, 0, tzinfo=timezone.utc),
        raw_text="签到开始",
        message_id_hint="mid-1",
    )
    store.record_hit(event, location=None)

    now_epoch = int(event.hit_at.timestamp()) + 10
    assert store.seen_recent_hit("digest-1", "目标群", now_epoch, window_seconds=30)
    assert not store.seen_recent_hit("digest-1", "目标群", now_epoch, window_seconds=5)

    store.close()
