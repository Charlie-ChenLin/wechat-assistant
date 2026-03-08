from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import MessageSnapshot


class AutomationBackend(ABC):
    @abstractmethod
    def snapshot_messages(self, target_group: str, limit: int) -> list[MessageSnapshot]:
        raise NotImplementedError

    @abstractmethod
    def open_target_group(self, group_name: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def notify_hit(self, title: str, subtitle: str, body: str, level: int) -> bool:
        raise NotImplementedError

    def trigger_alarm_now(
        self,
        alarm_name: str,
        alarm_body: str = "",
        mode: str = "both",
        clock_shortcut_name: str = "微信签到-时钟闹钟",
    ) -> bool:
        return False
