from __future__ import annotations

from pathlib import Path

import pytest

from wechat_checkin_assistant.config import load_location_config, load_rules_config


def test_load_rules_success(tmp_path: Path) -> None:
    rules_file = tmp_path / "rules.yaml"
    rules_file.write_text(
        """
        target_group: "测试群"
        keywords: ["签到"]
        sign_check_window_minutes: 5
        dedupe_window_seconds: 60
        poll_interval_seconds: 2
        pipeline_schedule:
          interval_mode:
            enabled: true
            k_minutes: 1
            windows:
              - "08:00-10:00"
          point_mode:
            enabled: true
            k_minutes: 1
            times:
              - "08:30"
              - "21:15"
        recent_message_limit: 5
        notification_level: 2
        alarm_mode: reminder
        clock_shortcut_name: "我的时钟闹钟"
        auto_open_target_group: true
        db_capture_enabled: true
        db_capture_preferred: false
        db_auto_decrypt: true
        db_decrypt_repo_dir: "./wechat-db-decrypt-macos"
        db_decrypted_dir: "./cache/decrypted"
        db_keys_file: "./wechat_keys.json"
        """,
        encoding="utf-8",
    )

    rules = load_rules_config(rules_file)

    assert rules.target_group == "测试群"
    assert rules.keywords == ["签到"]
    assert rules.sign_check_window_minutes == 5
    assert rules.dedupe_window_seconds == 60
    assert rules.schedule_interval_enabled is True
    assert rules.schedule_interval_k_minutes == 1
    assert rules.schedule_interval_windows == ["08:00-10:00"]
    assert rules.schedule_point_enabled is True
    assert rules.schedule_point_k_minutes == 1
    assert rules.schedule_point_times == ["08:30", "21:15"]
    assert rules.alarm_mode == "reminder"
    assert rules.clock_shortcut_name == "我的时钟闹钟"
    assert rules.db_capture_enabled is True
    assert rules.db_capture_preferred is False
    assert rules.db_auto_decrypt is True
    assert rules.db_decrypt_repo_dir == "./wechat-db-decrypt-macos"
    assert rules.db_decrypted_dir == "./cache/decrypted"
    assert rules.db_keys_file == "./wechat_keys.json"


def test_load_rules_missing_group(tmp_path: Path) -> None:
    rules_file = tmp_path / "rules.yaml"
    rules_file.write_text("keywords: ['签到']\n", encoding="utf-8")

    with pytest.raises(ValueError, match="target_group"):
        load_rules_config(rules_file)


def test_load_rules_defaults_enable_db_capture_preferred(tmp_path: Path) -> None:
    rules_file = tmp_path / "rules.yaml"
    rules_file.write_text(
        """
        target_group: "测试群"
        keywords: ["签到"]
        """,
        encoding="utf-8",
    )

    rules = load_rules_config(rules_file)
    assert rules.db_capture_enabled is True
    assert rules.db_capture_preferred is True
    assert rules.schedule_interval_enabled is True
    assert rules.schedule_interval_k_minutes == 3
    assert rules.schedule_interval_windows == ["08:00-22:00"]
    assert rules.schedule_point_enabled is False


def test_load_rules_from_unified_placeholder(tmp_path: Path) -> None:
    unified_file = tmp_path / "unified.yaml"
    unified_file.write_text(
        """
        rules:
          target_group: "统一配置群"
          keywords: ["签到"]
          pipeline_schedule:
            interval_mode:
              enabled: true
              k_minutes: 3
              windows: ["09:00-21:00"]
            point_mode:
              enabled: false
              k_minutes: 3
              times: []
        location:
          mode: "mock"
          mock:
            lat: 1.1
            lng: 2.2
        """,
        encoding="utf-8",
    )
    rules_file = tmp_path / "rules.yaml"
    rules_file.write_text(
        """
        use_unified_config: true
        unified_config_path: "unified.yaml"
        unified_section: "rules"
        """,
        encoding="utf-8",
    )

    rules = load_rules_config(rules_file)
    assert rules.target_group == "统一配置群"
    assert rules.schedule_interval_enabled is True
    assert rules.schedule_interval_windows == ["09:00-21:00"]


def test_load_location_from_unified_placeholder(tmp_path: Path) -> None:
    unified_file = tmp_path / "unified.yaml"
    unified_file.write_text(
        """
        rules:
          target_group: "统一配置群"
          keywords: ["签到"]
        location:
          mode: "mock"
          mock:
            lat: 31.23
            lng: 121.47
            accuracy_m: 30
            jitter_m: 2
        """,
        encoding="utf-8",
    )
    location_file = tmp_path / "location.yaml"
    location_file.write_text(
        """
        use_unified_config: true
        unified_config_path: "unified.yaml"
        unified_section: "location"
        """,
        encoding="utf-8",
    )

    config = load_location_config(location_file)
    assert config.mode == "mock"
    assert config.mock_lat == 31.23
    assert config.mock_lng == 121.47


def test_load_location_default_when_missing(tmp_path: Path) -> None:
    config = load_location_config(tmp_path / "location.yaml")
    assert config.mode == "off"


def test_load_location_yaml_off_literal(tmp_path: Path) -> None:
    location_file = tmp_path / "location.yaml"
    location_file.write_text("mode: off\n", encoding="utf-8")

    config = load_location_config(location_file)
    assert config.mode == "off"


def test_load_rules_rejects_invalid_alarm_mode(tmp_path: Path) -> None:
    rules_file = tmp_path / "rules.yaml"
    rules_file.write_text(
        """
        target_group: "测试群"
        keywords: ["签到"]
        alarm_mode: invalid-mode
        """,
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="alarm_mode"):
        load_rules_config(rules_file)


def test_load_rules_accepts_clock_mode(tmp_path: Path) -> None:
    rules_file = tmp_path / "rules.yaml"
    rules_file.write_text(
        """
        target_group: "测试群"
        keywords: ["签到"]
        alarm_mode: clock
        """,
        encoding="utf-8",
    )

    rules = load_rules_config(rules_file)
    assert rules.alarm_mode == "clock"
    assert rules.clock_shortcut_name == "微信签到-时钟闹钟"


def test_load_rules_rejects_invalid_schedule_interval(tmp_path: Path) -> None:
    rules_file = tmp_path / "rules.yaml"
    rules_file.write_text(
        """
        target_group: "测试群"
        keywords: ["签到"]
        pipeline_schedule:
          interval_mode:
            enabled: true
            k_minutes: 1
            windows:
              - "invalid-window"
        """,
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="HH:MM"):
        load_rules_config(rules_file)


def test_load_rules_rejects_enabled_point_mode_without_times(tmp_path: Path) -> None:
    rules_file = tmp_path / "rules.yaml"
    rules_file.write_text(
        """
        target_group: "测试群"
        keywords: ["签到"]
        pipeline_schedule:
          point_mode:
            enabled: true
            k_minutes: 1
            times: []
        """,
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="point_mode\\.times"):
        load_rules_config(rules_file)
