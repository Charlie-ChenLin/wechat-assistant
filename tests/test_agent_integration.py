from __future__ import annotations

from datetime import datetime, timezone

from wechat_checkin_assistant.agent import CheckinAgent
from wechat_checkin_assistant.backends.base import AutomationBackend
from wechat_checkin_assistant.config import RulesConfig
from wechat_checkin_assistant.database import StateStore
from wechat_checkin_assistant.location.null_provider import NullLocationProvider
from wechat_checkin_assistant.models import MessageSnapshot


class FakeBackend(AutomationBackend):
    def __init__(self, snapshots: list[MessageSnapshot]):
        self._snapshots = snapshots
        self.notify_calls = 0
        self.open_calls = 0
        self.alarm_calls = 0
        self.alarm_modes: list[str] = []
        self.clock_shortcut_names: list[str] = []

    def snapshot_messages(self, target_group: str, limit: int) -> list[MessageSnapshot]:
        return self._snapshots[:limit]

    def open_target_group(self, group_name: str) -> bool:
        self.open_calls += 1
        return True

    def notify_hit(self, title: str, subtitle: str, body: str, level: int) -> bool:
        self.notify_calls += 1
        return True

    def trigger_alarm_now(
        self,
        alarm_name: str,
        alarm_body: str = "",
        mode: str = "both",
        clock_shortcut_name: str = "微信签到-时钟闹钟",
    ) -> bool:
        self.alarm_calls += 1
        self.alarm_modes.append(mode)
        self.clock_shortcut_names.append(clock_shortcut_name)
        return True


def test_agent_dedupes_repeated_message(tmp_path) -> None:
    snapshots = [
        MessageSnapshot(
            group_name="目标群",
            message_text="请大家立即签到",
            message_id_hint="m-1",
            seen_at=datetime.now(timezone.utc),
        )
    ]

    backend = FakeBackend(snapshots)
    store = StateStore(tmp_path / "state.sqlite")
    config = RulesConfig(
        target_group="目标群",
        keywords=["签到"],
        dedupe_window_seconds=180,
        poll_interval_seconds=3,
    )

    agent = CheckinAgent(
        rules_config=config,
        backend=backend,
        state_store=store,
        location_provider=NullLocationProvider(),
    )

    first = agent.run_once()
    second = agent.run_once()

    assert first.hit_event is not None
    assert not first.deduped
    assert second.hit_event is not None
    assert second.deduped
    assert backend.notify_calls == 1
    assert backend.alarm_calls == 1
    assert backend.alarm_modes == ["both"]
    assert backend.clock_shortcut_names == ["微信签到-时钟闹钟"]
    assert backend.open_calls == 1

    store.close()
