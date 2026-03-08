from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(slots=True)
class RulesConfig:
    target_group: str
    keywords: list[str]
    regex_patterns: list[str] = field(default_factory=list)
    sign_check_window_minutes: int = 3
    dedupe_window_seconds: int = 180
    poll_interval_seconds: int = 3
    recent_message_limit: int = 5
    notification_level: int = 2
    alarm_mode: str = "both"
    clock_shortcut_name: str = "微信签到-时钟闹钟"
    auto_open_target_group: bool = True
    switch_group_if_mismatch: bool = True
    ocr_fallback_enabled: bool = True
    background_capture_enabled: bool = False
    db_capture_enabled: bool = False
    db_capture_preferred: bool = True
    db_auto_decrypt: bool = False
    db_decrypt_repo_dir: str = "wechat-db-decrypt-macos"
    db_decrypted_dir: str = ""
    db_keys_file: str = ""
    feature_flags: dict[str, bool] = field(default_factory=dict)


@dataclass(slots=True)
class LocationConfig:
    mode: str = "off"
    mock_lat: float = 0.0
    mock_lng: float = 0.0
    mock_accuracy_m: float = 50.0
    mock_jitter_m: float = 0.0


@dataclass(slots=True)
class PathsConfig:
    config_dir: Path
    scripts_dir: Path
    state_db_path: Path
    log_file_path: Path


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}
    if not isinstance(data, dict):
        raise ValueError(f"YAML root must be a mapping: {path}")
    return data


def load_rules_config(path: Path) -> RulesConfig:
    raw = _read_yaml(path)
    target_group = str(raw.get("target_group", "")).strip()
    if not target_group:
        raise ValueError("rules.yaml missing non-empty target_group")

    keywords = [str(k).strip() for k in raw.get("keywords", []) if str(k).strip()]
    if not keywords:
        raise ValueError("rules.yaml must include at least one keyword")

    regex_patterns = [
        str(item).strip() for item in raw.get("regex_patterns", []) if str(item).strip()
    ]

    feature_flags_raw = raw.get("feature_flags", {})
    if not isinstance(feature_flags_raw, dict):
        raise ValueError("feature_flags must be a mapping")

    config = RulesConfig(
        target_group=target_group,
        keywords=keywords,
        regex_patterns=regex_patterns,
        sign_check_window_minutes=int(raw.get("sign_check_window_minutes", 3)),
        dedupe_window_seconds=int(raw.get("dedupe_window_seconds", 180)),
        poll_interval_seconds=int(raw.get("poll_interval_seconds", 3)),
        recent_message_limit=int(raw.get("recent_message_limit", 5)),
        notification_level=int(raw.get("notification_level", 2)),
        alarm_mode=str(raw.get("alarm_mode", "both")).strip().lower(),
        clock_shortcut_name=str(raw.get("clock_shortcut_name", "微信签到-时钟闹钟")).strip(),
        auto_open_target_group=bool(raw.get("auto_open_target_group", True)),
        switch_group_if_mismatch=bool(raw.get("switch_group_if_mismatch", True)),
        ocr_fallback_enabled=bool(raw.get("ocr_fallback_enabled", True)),
        background_capture_enabled=bool(raw.get("background_capture_enabled", False)),
        db_capture_enabled=bool(raw.get("db_capture_enabled", False)),
        db_capture_preferred=bool(raw.get("db_capture_preferred", True)),
        db_auto_decrypt=bool(raw.get("db_auto_decrypt", False)),
        db_decrypt_repo_dir=str(raw.get("db_decrypt_repo_dir", "wechat-db-decrypt-macos")).strip(),
        db_decrypted_dir=str(raw.get("db_decrypted_dir", "")).strip(),
        db_keys_file=str(raw.get("db_keys_file", "")).strip(),
        feature_flags={k: bool(v) for k, v in feature_flags_raw.items()},
    )

    if config.dedupe_window_seconds < 1:
        raise ValueError("dedupe_window_seconds must be >= 1")
    if config.sign_check_window_minutes < 1:
        raise ValueError("sign_check_window_minutes must be >= 1")
    if config.poll_interval_seconds < 1:
        raise ValueError("poll_interval_seconds must be >= 1")
    if config.recent_message_limit < 1:
        raise ValueError("recent_message_limit must be >= 1")
    if config.notification_level not in (1, 2, 3):
        raise ValueError("notification_level must be 1, 2, or 3")
    if config.alarm_mode not in {"alarm", "reminder", "both", "clock"}:
        raise ValueError("alarm_mode must be one of: alarm, reminder, both, clock")
    if not config.clock_shortcut_name:
        raise ValueError("clock_shortcut_name must be non-empty")

    return config


def load_location_config(path: Path) -> LocationConfig:
    if not path.exists():
        return LocationConfig()

    raw = _read_yaml(path)
    mode_raw = raw.get("mode", "off")
    if mode_raw is False:
        mode = "off"
    elif mode_raw is True:
        mode = "mock"
    else:
        mode = str(mode_raw).strip().lower()
    if mode not in {"off", "mock", "command_bridge"}:
        raise ValueError("location mode must be one of: off, mock, command_bridge")

    return LocationConfig(
        mode=mode,
        mock_lat=float(raw.get("mock", {}).get("lat", 0.0)),
        mock_lng=float(raw.get("mock", {}).get("lng", 0.0)),
        mock_accuracy_m=float(raw.get("mock", {}).get("accuracy_m", 50.0)),
        mock_jitter_m=float(raw.get("mock", {}).get("jitter_m", 0.0)),
    )
