from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from wechat_checkin_assistant.backends.applescript_backend import (
    AppleScriptBackend,
    AppleScriptPaths,
)
from wechat_checkin_assistant.models import MessageSnapshot


def _build_backend(tmp_path: Path) -> AppleScriptBackend:
    snapshot = tmp_path / "snapshot.scpt"
    open_group = tmp_path / "open.scpt"
    notify = tmp_path / "notify.scpt"
    alarm = tmp_path / "alarm.scpt"
    bounds = tmp_path / "bounds.scpt"
    ocr = tmp_path / "ocr.swift"

    for path in [snapshot, open_group, notify, alarm, bounds, ocr]:
        path.write_text("", encoding="utf-8")

    return AppleScriptBackend(
        script_paths=AppleScriptPaths(
            snapshot_script=snapshot,
            open_group_script=open_group,
            notify_script=notify,
            alarm_script=alarm,
            main_window_bounds_script=bounds,
            ocr_script=ocr,
        )
    )


def test_snapshot_falls_back_to_ocr_when_ax_is_noise(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    backend = _build_backend(tmp_path)

    def fake_run_script(script_path: Path, args: list[str]) -> str:
        if script_path.name == "snapshot.scpt":
            return json.dumps(
                [
                    {
                        "group_name": "目标群",
                        "message_text": "长按 ⌘Q 退出微信",
                        "message_id_hint": "ax-1",
                    }
                ]
            )
        if script_path.name == "bounds.scpt":
            return "0,0,100,100"
        return "ok"

    monkeypatch.setattr(backend, "_run_script", fake_run_script)
    monkeypatch.setattr(backend, "_is_target_group_active", lambda _group: True)
    monkeypatch.setattr(
        backend,
        "_capture_and_ocr_lines",
        lambda _bounds, region="full": ["请立即签到", "其他文本"],
    )

    snapshots = backend.snapshot_messages(target_group="目标群", limit=5)

    assert len(snapshots) == 2
    assert snapshots[0].message_text == "请立即签到"
    assert snapshots[0].message_id_hint.startswith("ocr-")


def test_trigger_alarm_uses_alarm_script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    backend = _build_backend(tmp_path)

    called = {}

    def fake_run_command_with_output(command: list[str], timeout_seconds: int) -> str:
        called["command"] = command
        called["timeout_seconds"] = timeout_seconds
        return "ok"

    monkeypatch.setattr(backend, "_run_command_with_output", fake_run_command_with_output)
    ok = backend.trigger_alarm_now("目标群-签到", "请立即签到")

    assert ok is True
    assert called["command"][0] == "osascript"
    assert called["command"][1].endswith("alarm.scpt")
    assert called["command"][2:] == ["目标群-签到", "请立即签到", "both", "微信签到-时钟闹钟"]
    assert called["timeout_seconds"] == 20


def test_snapshot_keeps_ax_when_ax_has_real_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    backend = _build_backend(tmp_path)

    def fake_run_script(script_path: Path, args: list[str]) -> str:
        if script_path.name == "snapshot.scpt":
            return json.dumps(
                [
                    {
                        "group_name": "目标群",
                        "message_text": "请大家签到",
                        "message_id_hint": "ax-1",
                    }
                ]
            )
        return ""

    monkeypatch.setattr(backend, "_run_script", fake_run_script)
    monkeypatch.setattr(backend, "_is_target_group_active", lambda _group: True)

    def should_not_call(_bounds, region="full"):
        raise AssertionError("OCR should not run when AX data is usable")

    monkeypatch.setattr(backend, "_capture_and_ocr_lines", should_not_call)

    snapshots = backend.snapshot_messages(target_group="目标群", limit=5)

    assert len(snapshots) == 1
    assert snapshots[0].message_text == "请大家签到"
    assert snapshots[0].message_id_hint == "ax-1"


def test_snapshot_returns_empty_when_group_verification_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _build_backend(tmp_path)

    monkeypatch.setattr(backend, "_is_target_group_active", lambda _group: False)
    monkeypatch.setattr(backend, "open_target_group", lambda _group: False)

    def should_not_call(*_args, **_kwargs):
        raise AssertionError("snapshot should not proceed when group verification fails")

    monkeypatch.setattr(backend, "_snapshot_by_ax", should_not_call)

    snapshots = backend.snapshot_messages(target_group="目标群", limit=5)
    assert snapshots == []


def test_snapshot_does_not_switch_when_auto_switch_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _build_backend(tmp_path)
    backend._switch_group_if_mismatch = False

    monkeypatch.setattr(backend, "_is_target_group_active", lambda _group: False)

    called = {"open": False}

    def fake_open(_group: str) -> bool:
        called["open"] = True
        return True

    monkeypatch.setattr(backend, "open_target_group", fake_open)

    snapshots = backend.snapshot_messages(target_group="目标群", limit=5)
    assert snapshots == []
    assert called["open"] is False


def test_snapshot_uses_db_when_db_preferred(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    backend = _build_backend(tmp_path)
    backend._db_capture_enabled = True
    backend._db_capture_preferred = True

    class FakeDBFetcher:
        def snapshot_messages(self, target_group: str, limit: int) -> list[MessageSnapshot]:
            return [
                MessageSnapshot(
                    group_name=target_group,
                    message_text="本地DB抓到签到消息",
                    message_id_hint="db-1",
                    seen_at=datetime(2026, 3, 8, tzinfo=timezone.utc),
                )
            ]

    backend._db_fetcher = FakeDBFetcher()

    def should_not_call(*_args, **_kwargs):
        raise AssertionError("UI snapshot should not run when db preferred and db has data")

    monkeypatch.setattr(backend, "_snapshot_by_ui", should_not_call)

    snapshots = backend.snapshot_messages(target_group="目标群", limit=5)
    assert len(snapshots) == 1
    assert snapshots[0].message_id_hint == "db-1"


def test_snapshot_falls_back_to_db_when_ui_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _build_backend(tmp_path)
    backend._db_capture_enabled = True
    backend._db_capture_preferred = False

    class FakeDBFetcher:
        def snapshot_messages(self, target_group: str, limit: int) -> list[MessageSnapshot]:
            return [
                MessageSnapshot(
                    group_name=target_group,
                    message_text="签到提醒",
                    message_id_hint="db-2",
                    seen_at=datetime(2026, 3, 8, tzinfo=timezone.utc),
                )
            ]

    backend._db_fetcher = FakeDBFetcher()
    monkeypatch.setattr(backend, "_snapshot_by_ui", lambda _group, _limit: [])

    snapshots = backend.snapshot_messages(target_group="目标群", limit=5)
    assert len(snapshots) == 1
    assert snapshots[0].message_id_hint == "db-2"
