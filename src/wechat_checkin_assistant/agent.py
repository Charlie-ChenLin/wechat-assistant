from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime

from .b_mode import BModeFeatureFlags, HammerspoonBridge
from .config import RulesConfig
from .database import StateStore
from .location.base import LocationProvider
from .models import HitEvent
from .rules import RuleEngine
from .scheduler import PipelineScheduler
from .backends.base import AutomationBackend


@dataclass(slots=True)
class AgentCycleResult:
    hit_event: HitEvent | None
    deduped: bool


class CheckinAgent:
    def __init__(
        self,
        rules_config: RulesConfig,
        backend: AutomationBackend,
        state_store: StateStore,
        location_provider: LocationProvider,
        logger: logging.Logger | None = None,
    ):
        self._rules = rules_config
        self._backend = backend
        self._state = state_store
        self._location_provider = location_provider
        self._rule_engine = RuleEngine(rules_config)
        self._scheduler = PipelineScheduler(rules_config)
        self._logger = logger or logging.getLogger("wechat_checkin_assistant.agent")

        flags = BModeFeatureFlags.from_mapping(rules_config.feature_flags)
        self._b_mode = HammerspoonBridge(flags)
        self._b_mode.start()

    def run_forever(self) -> None:
        if self._scheduler.enabled:
            self._logger.info(
                "agent started in schedule mode: interval_enabled=%s point_enabled=%s",
                self._scheduler.interval_enabled,
                self._scheduler.point_enabled,
            )
            while True:
                cycle_started = time.monotonic()
                now = datetime.now().astimezone()
                reasons = self._scheduler.consume_due_reasons(now=now)
                if reasons:
                    self._logger.info("scheduled trigger fired: %s", ",".join(reasons))
                    try:
                        self.run_once()
                    except Exception:  # noqa: BLE001
                        self._logger.exception("agent cycle failed")

                elapsed = time.monotonic() - cycle_started
                sleep_seconds = max(1.0 - elapsed, 0.1)
                time.sleep(sleep_seconds)
            return

        self._logger.info("agent started, polling every %ss", self._rules.poll_interval_seconds)
        while True:
            cycle_started = time.monotonic()
            try:
                self.run_once()
            except Exception:  # noqa: BLE001
                self._logger.exception("agent cycle failed")

            elapsed = time.monotonic() - cycle_started
            sleep_seconds = max(float(self._rules.poll_interval_seconds) - elapsed, 0.1)
            time.sleep(sleep_seconds)

    def run_once(self) -> AgentCycleResult:
        snapshots = self._backend.snapshot_messages(
            target_group=self._rules.target_group,
            limit=self._rules.recent_message_limit,
        )

        match = self._rule_engine.find_hit(snapshots)
        if not match:
            return AgentCycleResult(hit_event=None, deduped=False)

        now_epoch = int(match.event.hit_at.timestamp())
        if self._state.seen_recent_hit(
            digest=match.event.digest,
            group_name=match.event.group_name,
            now_epoch=now_epoch,
            window_seconds=self._rules.dedupe_window_seconds,
        ):
            self._logger.info("deduped hit: %s", match.event.digest)
            return AgentCycleResult(hit_event=match.event, deduped=True)

        location = self._safe_get_location(match.event)
        title, subtitle, body = self._build_notification(match.event, location)

        self._backend.notify_hit(
            title=title,
            subtitle=subtitle,
            body=body,
            level=self._rules.notification_level,
        )
        alarm_name = f"{match.event.group_name}-签到"
        self._backend.trigger_alarm_now(
            alarm_name=alarm_name,
            alarm_body=body,
            mode=self._rules.alarm_mode,
            clock_shortcut_name=self._rules.clock_shortcut_name,
        )

        if self._rules.auto_open_target_group:
            opened = self._backend.open_target_group(self._rules.target_group)
            if opened:
                self._state.set_last_opened_group(
                    group_name=self._rules.target_group,
                    opened_at_epoch=now_epoch,
                )

        self._state.record_hit(match.event, location)
        self._b_mode.on_hit(match.event)
        self._logger.info("hit processed: %s", match.event.digest)
        return AgentCycleResult(hit_event=match.event, deduped=False)

    def _safe_get_location(self, event: HitEvent):
        try:
            return self._location_provider.get_location(
                context={"group_name": event.group_name, "digest": event.digest}
            )
        except Exception:  # noqa: BLE001
            self._logger.exception("location provider failed")
            return None

    @staticmethod
    def _build_notification(event: HitEvent, location) -> tuple[str, str, str]:
        title = "微信签到提醒"
        subtitle = event.group_name
        body = event.raw_text[:120]
        if location:
            body = f"{body} (location: {location.lat:.5f},{location.lng:.5f})"
        return title, subtitle, body
