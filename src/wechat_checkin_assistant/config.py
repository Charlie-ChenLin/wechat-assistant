from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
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
    schedule_interval_enabled: bool = True
    schedule_interval_k_minutes: int = 3
    schedule_interval_windows: list[str] = field(default_factory=lambda: ["08:00-22:00"])
    schedule_point_enabled: bool = False
    schedule_point_k_minutes: int = 3
    schedule_point_times: list[str] = field(default_factory=list)
    recent_message_limit: int = 5
    notification_level: int = 2
    alarm_mode: str = "both"
    clock_shortcut_name: str = "微信签到-时钟闹钟"
    auto_open_target_group: bool = True
    switch_group_if_mismatch: bool = True
    ocr_fallback_enabled: bool = True
    background_capture_enabled: bool = False
    db_capture_enabled: bool = True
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


_HHMM_PATTERN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _parse_hhmm(value: str) -> tuple[int, int]:
    text = value.strip()
    matched = _HHMM_PATTERN.fullmatch(text)
    if not matched:
        raise ValueError(f"invalid HH:MM time: {value}")
    return int(matched.group(1)), int(matched.group(2))


def _validate_interval_window(value: str) -> None:
    text = value.strip()
    parts = [item.strip() for item in text.split("-", 1)]
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError(f"invalid interval window format, expected HH:MM-HH:MM: {value}")

    start_hour, start_minute = _parse_hhmm(parts[0])
    end_hour, end_minute = _parse_hhmm(parts[1])
    if start_hour == end_hour and start_minute == end_minute:
        raise ValueError(f"interval window start and end cannot be equal: {value}")


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}
    if not isinstance(data, dict):
        raise ValueError(f"YAML root must be a mapping: {path}")
    return data


def _resolve_unified_section(raw: dict[str, Any], source_path: Path, section: str) -> dict[str, Any]:
    if not bool(raw.get("use_unified_config", False)):
        return raw

    unified_path_raw = str(raw.get("unified_config_path", "unified.yaml")).strip()
    if not unified_path_raw:
        raise ValueError(f"{source_path.name} missing unified_config_path")

    unified_path = Path(unified_path_raw).expanduser()
    if not unified_path.is_absolute():
        unified_path = (source_path.parent / unified_path).resolve()

    unified_root = _read_yaml(unified_path)
    section_name = str(raw.get("unified_section", section)).strip() or section
    section_data = unified_root.get(section_name)
    if not isinstance(section_data, dict):
        raise ValueError(f"unified config section must be a mapping: {section_name}")
    return section_data


def load_rules_config(path: Path) -> RulesConfig:
    raw = _resolve_unified_section(_read_yaml(path), path, section="rules")
    target_group = str(raw.get("target_group", "")).strip()
    if not target_group:
        raise ValueError("rules.yaml missing non-empty target_group")

    keywords = [str(k).strip() for k in raw.get("keywords", []) if str(k).strip()]
    if not keywords:
        raise ValueError("rules.yaml must include at least one keyword")

    regex_patterns = [
        str(item).strip() for item in raw.get("regex_patterns", []) if str(item).strip()
    ]

    schedule_raw = raw.get("pipeline_schedule", {})
    if not isinstance(schedule_raw, dict):
        raise ValueError("pipeline_schedule must be a mapping")

    interval_raw = schedule_raw.get("interval_mode", {})
    if not isinstance(interval_raw, dict):
        raise ValueError("pipeline_schedule.interval_mode must be a mapping")

    point_raw = schedule_raw.get("point_mode", {})
    if not isinstance(point_raw, dict):
        raise ValueError("pipeline_schedule.point_mode must be a mapping")

    schedule_interval_windows = [
        str(item).strip()
        for item in interval_raw.get("windows", ["08:00-22:00"])
        if str(item).strip()
    ]
    schedule_point_times = [
        str(item).strip() for item in point_raw.get("times", []) if str(item).strip()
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
        schedule_interval_enabled=bool(interval_raw.get("enabled", True)),
        schedule_interval_k_minutes=int(interval_raw.get("k_minutes", 3)),
        schedule_interval_windows=schedule_interval_windows,
        schedule_point_enabled=bool(point_raw.get("enabled", False)),
        schedule_point_k_minutes=int(point_raw.get("k_minutes", 3)),
        schedule_point_times=schedule_point_times,
        recent_message_limit=int(raw.get("recent_message_limit", 5)),
        notification_level=int(raw.get("notification_level", 2)),
        alarm_mode=str(raw.get("alarm_mode", "both")).strip().lower(),
        clock_shortcut_name=str(raw.get("clock_shortcut_name", "微信签到-时钟闹钟")).strip(),
        auto_open_target_group=bool(raw.get("auto_open_target_group", True)),
        switch_group_if_mismatch=bool(raw.get("switch_group_if_mismatch", True)),
        ocr_fallback_enabled=bool(raw.get("ocr_fallback_enabled", True)),
        background_capture_enabled=bool(raw.get("background_capture_enabled", False)),
        db_capture_enabled=bool(raw.get("db_capture_enabled", True)),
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
    if config.schedule_interval_k_minutes < 1:
        raise ValueError("pipeline_schedule.interval_mode.k_minutes must be >= 1")
    if config.schedule_point_k_minutes < 1:
        raise ValueError("pipeline_schedule.point_mode.k_minutes must be >= 1")
    if config.recent_message_limit < 1:
        raise ValueError("recent_message_limit must be >= 1")
    if config.notification_level not in (1, 2, 3):
        raise ValueError("notification_level must be 1, 2, or 3")
    if config.alarm_mode not in {"alarm", "reminder", "both", "clock"}:
        raise ValueError("alarm_mode must be one of: alarm, reminder, both, clock")
    if not config.clock_shortcut_name:
        raise ValueError("clock_shortcut_name must be non-empty")
    for window in config.schedule_interval_windows:
        _validate_interval_window(window)
    for point in config.schedule_point_times:
        _parse_hhmm(point)
    if config.schedule_interval_enabled and not config.schedule_interval_windows:
        raise ValueError("pipeline_schedule.interval_mode.windows must be non-empty when enabled")
    if config.schedule_point_enabled and not config.schedule_point_times:
        raise ValueError("pipeline_schedule.point_mode.times must be non-empty when enabled")

    return config


def load_location_config(path: Path) -> LocationConfig:
    if not path.exists():
        return LocationConfig()

    raw = _resolve_unified_section(_read_yaml(path), path, section="location")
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
