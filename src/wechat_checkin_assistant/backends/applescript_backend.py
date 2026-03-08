from __future__ import annotations

import difflib
import json
import logging
import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from ..models import MessageSnapshot
from .base import AutomationBackend
from .local_db_fetcher import LocalDBMessageFetcher


@dataclass(slots=True)
class AppleScriptPaths:
    snapshot_script: Path
    open_group_script: Path
    notify_script: Path
    alarm_script: Path | None = None
    main_window_bounds_script: Path | None = None
    ocr_script: Path | None = None
    window_id_script: Path | None = None


class AppleScriptBackend(AutomationBackend):
    def __init__(
        self,
        script_paths: AppleScriptPaths,
        timeout_seconds: int = 8,
        ocr_fallback_enabled: bool = True,
        background_capture_enabled: bool = False,
        switch_group_if_mismatch: bool = True,
        db_capture_enabled: bool = False,
        db_capture_preferred: bool = True,
        db_fetcher: LocalDBMessageFetcher | None = None,
        ui_capture_enabled: bool = True,
    ):
        self._script_paths = script_paths
        self._timeout_seconds = timeout_seconds
        self._ocr_fallback_enabled = ocr_fallback_enabled
        self._background_capture_enabled = background_capture_enabled
        self._switch_group_if_mismatch = switch_group_if_mismatch
        self._db_capture_enabled = db_capture_enabled
        self._db_capture_preferred = db_capture_preferred
        self._db_fetcher = db_fetcher
        self._ui_capture_enabled = ui_capture_enabled
        self._logger = logging.getLogger("wechat_checkin_assistant.applescript")

    def snapshot_messages(self, target_group: str, limit: int) -> list[MessageSnapshot]:
        if self._db_capture_enabled and self._db_capture_preferred:
            db_snapshots = self._snapshot_by_db(target_group, limit)
            if db_snapshots:
                return db_snapshots

        if self._ui_capture_enabled:
            ui_snapshots = self._snapshot_by_ui(target_group, limit)
            if ui_snapshots:
                return ui_snapshots

        if self._db_capture_enabled and not self._db_capture_preferred:
            return self._snapshot_by_db(target_group, limit)

        return []

    def _snapshot_by_ui(self, target_group: str, limit: int) -> list[MessageSnapshot]:
        if not self._is_target_group_active(target_group):
            if not self._switch_group_if_mismatch:
                self._logger.warning(
                    "target group is not active and auto-switch is disabled: %s",
                    target_group,
                )
                return []

            self._logger.info("target group not active, attempting switch: %s", target_group)
            if not self.open_target_group(target_group):
                self._logger.warning("failed to verify target group after switch: %s", target_group)
                return []

        ax_snapshots = self._snapshot_by_ax(target_group, limit)
        if ax_snapshots and not self._looks_like_overlay_noise(ax_snapshots):
            return ax_snapshots

        if not self._ocr_fallback_enabled:
            return ax_snapshots

        ocr_snapshots = self._snapshot_by_ocr(target_group, limit)
        if ocr_snapshots:
            self._logger.info("snapshot fallback switched to OCR, lines=%s", len(ocr_snapshots))
            return ocr_snapshots

        return ax_snapshots

    def _snapshot_by_db(self, target_group: str, limit: int) -> list[MessageSnapshot]:
        if not self._db_capture_enabled:
            return []
        if self._db_fetcher is None:
            self._logger.warning("db_capture_enabled=true but db fetcher is not configured")
            return []

        snapshots = self._db_fetcher.snapshot_messages(target_group=target_group, limit=limit)
        if snapshots:
            self._logger.info("snapshot source local-db, lines=%s", len(snapshots))
        return snapshots

    def open_target_group(self, group_name: str) -> bool:
        for attempt in range(1, 4):
            output = self._run_script(self._script_paths.open_group_script, [group_name])
            if not output:
                continue

            time.sleep(0.4)
            if self._is_target_group_active(group_name):
                return True

            self._logger.warning(
                "group switch verification failed, attempt=%s, group=%s",
                attempt,
                group_name,
            )

        return False

    def notify_hit(self, title: str, subtitle: str, body: str, level: int) -> bool:
        output = self._run_script(
            self._script_paths.notify_script,
            [title, subtitle, body, str(level)],
        )
        return bool(output)

    def trigger_alarm_now(
        self,
        alarm_name: str,
        alarm_body: str = "",
        mode: str = "both",
        clock_shortcut_name: str = "微信签到-时钟闹钟",
    ) -> bool:
        script = self._script_paths.alarm_script
        if script is None:
            self._logger.warning("alarm script is not configured")
            return False

        command = ["osascript", str(script), alarm_name, alarm_body, mode, clock_shortcut_name]
        output = self._run_command_with_output(
            command,
            timeout_seconds=max(self._timeout_seconds, 20),
        )
        return bool(output)

    def _snapshot_by_ax(self, target_group: str, limit: int) -> list[MessageSnapshot]:
        output = self._run_script(
            self._script_paths.snapshot_script,
            [target_group, str(limit)],
        )
        if not output:
            return []

        try:
            payload = json.loads(output)
        except json.JSONDecodeError:
            self._logger.warning("snapshot script returned non-JSON output: %s", output)
            return []

        if not isinstance(payload, list):
            self._logger.warning("snapshot payload is not a list")
            return []

        snapshots: list[MessageSnapshot] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            snapshot = MessageSnapshot.from_mapping(item)
            if snapshot.group_name and snapshot.message_text:
                snapshots.append(snapshot)
        return snapshots

    def _snapshot_by_ocr(self, target_group: str, limit: int) -> list[MessageSnapshot]:
        bounds = self._get_main_window_bounds()
        ocr_lines = self._capture_and_ocr_lines(bounds, region="chat")
        if not ocr_lines:
            return []

        snapshots: list[MessageSnapshot] = []
        for index, line in enumerate(ocr_lines[: max(limit * 4, limit)], start=1):
            snapshots.append(
                MessageSnapshot.from_mapping(
                    {
                        "group_name": target_group,
                        "message_text": line,
                        "message_id_hint": f"ocr-{index}",
                    }
                )
            )
        return snapshots

    def _get_main_window_bounds(self) -> tuple[int, int, int, int] | None:
        script = self._script_paths.main_window_bounds_script
        if script is None:
            return None

        raw = self._run_script(script, [])
        if not raw:
            return None

        parts = [item.strip() for item in raw.split(",")]
        if len(parts) != 4:
            self._logger.warning("invalid window bounds output: %s", raw)
            return None

        try:
            x, y, width, height = (int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]))
        except ValueError:
            self._logger.warning("window bounds parse error: %s", raw)
            return None

        if width <= 0 or height <= 0:
            return None

        return x, y, width, height

    def _capture_and_ocr_lines(
        self,
        bounds: tuple[int, int, int, int] | None,
        region: str = "full",
    ) -> list[str]:
        ocr_script = self._script_paths.ocr_script
        if ocr_script is None or not ocr_script.exists():
            return []

        image_path = self._capture_region_image(bounds, region)
        if image_path is None:
            return []

        try:
            result = self._run_command_with_output(
                ["swift", str(ocr_script), str(image_path)],
                timeout_seconds=15,
            )
            if not result:
                return []

            try:
                payload = json.loads(result)
            except json.JSONDecodeError:
                self._logger.warning("OCR script returned non-JSON output")
                return []

            if not isinstance(payload, list):
                return []

            lines: list[str] = []
            seen: set[str] = set()
            for item in payload:
                if not isinstance(item, str):
                    continue
                text = self._clean_ocr_line(item)
                if not text:
                    continue
                if text in seen:
                    continue
                seen.add(text)
                lines.append(text)

            return lines
        finally:
            try:
                image_path.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                pass

    def _capture_region_image(
        self,
        bounds: tuple[int, int, int, int] | None,
        region: str,
    ) -> Path | None:
        if self._background_capture_enabled:
            image_path = self._capture_region_image_from_window(region)
            if image_path is not None:
                return image_path
            self._logger.warning("background capture unavailable; fallback to screen region capture")

        return self._capture_region_image_from_screen(bounds, region)

    def _capture_region_image_from_screen(
        self,
        bounds: tuple[int, int, int, int] | None,
        region: str,
    ) -> Path | None:
        if bounds is None:
            return None

        x, y, width, height = bounds
        x, y, width, height = self._derive_region_bounds(x, y, width, height, region)
        if width <= 0 or height <= 0:
            return None

        capture_region = f"{x},{y},{width},{height}"
        fd, temp_image_path = tempfile.mkstemp(prefix="wechat-window-", suffix=".png")
        image_path = Path(temp_image_path)
        os.close(fd)

        capture_ok = self._run_command(
            ["screencapture", "-x", "-R", capture_region, str(image_path)],
            timeout_seconds=4,
        )
        if not capture_ok:
            image_path.unlink(missing_ok=True)
            return None

        return image_path

    def _capture_region_image_from_window(self, region: str) -> Path | None:
        window_id = self._get_wechat_window_id()
        if window_id is None:
            return None

        fd, full_temp_path = tempfile.mkstemp(prefix="wechat-window-full-", suffix=".png")
        full_image_path = Path(full_temp_path)
        os.close(fd)

        capture_ok = self._run_command(
            ["screencapture", "-x", "-l", str(window_id), str(full_image_path)],
            timeout_seconds=4,
        )
        if not capture_ok:
            full_image_path.unlink(missing_ok=True)
            return None

        if region == "full":
            return full_image_path

        dimensions = self._read_image_dimensions(full_image_path)
        if dimensions is None:
            full_image_path.unlink(missing_ok=True)
            return None

        width, height = dimensions
        cx, cy, cw, ch = self._derive_region_bounds(0, 0, width, height, region)
        if cw <= 0 or ch <= 0:
            full_image_path.unlink(missing_ok=True)
            return None

        fd, crop_temp_path = tempfile.mkstemp(prefix="wechat-window-crop-", suffix=".png")
        crop_image_path = Path(crop_temp_path)
        os.close(fd)

        crop_ok = self._run_command(
            [
                "sips",
                "-c",
                str(ch),
                str(cw),
                "--cropOffset",
                str(cy),
                str(cx),
                str(full_image_path),
                "--out",
                str(crop_image_path),
            ],
            timeout_seconds=4,
        )
        full_image_path.unlink(missing_ok=True)
        if not crop_ok:
            crop_image_path.unlink(missing_ok=True)
            return None

        return crop_image_path

    def _read_image_dimensions(self, image_path: Path) -> tuple[int, int] | None:
        output = self._run_command_with_output(
            ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(image_path)],
            timeout_seconds=3,
        )
        if not output:
            return None

        width_match = re.search(r"pixelWidth:\s*(\d+)", output)
        height_match = re.search(r"pixelHeight:\s*(\d+)", output)
        if not width_match or not height_match:
            return None

        return int(width_match.group(1)), int(height_match.group(1))

    def _get_wechat_window_id(self) -> int | None:
        script = self._script_paths.window_id_script
        if script is None or not script.exists():
            return None

        raw = self._run_command_with_output(["swift", str(script)], timeout_seconds=6)
        if not raw:
            return None

        try:
            return int(raw.splitlines()[0].strip())
        except ValueError:
            self._logger.warning("invalid window id output: %s", raw)
            return None

    @staticmethod
    def _clean_ocr_line(text: str) -> str:
        cleaned = " ".join(text.strip().split())
        if len(cleaned) <= 1:
            return ""
        return cleaned

    @staticmethod
    def _derive_region_bounds(
        x: int,
        y: int,
        width: int,
        height: int,
        region: str,
    ) -> tuple[int, int, int, int]:
        if region == "chat":
            return (
                x + int(width * 0.33),
                y + int(height * 0.06),
                int(width * 0.66),
                int(height * 0.84),
            )
        if region == "title":
            return (
                x + int(width * 0.36),
                y + int(height * 0.00),
                int(width * 0.60),
                int(height * 0.12),
            )
        return x, y, width, height

    def _is_target_group_active(self, target_group: str) -> bool:
        bounds = self._get_main_window_bounds()
        title_lines = self._capture_and_ocr_lines(bounds, region="title")
        if not title_lines:
            return False

        target_norm = self._normalize_text(target_group)
        if not target_norm:
            return False

        for line in title_lines:
            line_norm = self._normalize_text(line)
            if not line_norm:
                continue
            if target_norm in line_norm or line_norm in target_norm:
                return True

            ratio = difflib.SequenceMatcher(None, target_norm, line_norm).ratio()
            if ratio >= 0.62 and len(line_norm) >= 6:
                return True

        return False

    @staticmethod
    def _normalize_text(text: str) -> str:
        return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", text).casefold()

    @staticmethod
    def _looks_like_overlay_noise(snapshots: list[MessageSnapshot]) -> bool:
        if not snapshots:
            return True

        texts = [snapshot.message_text.strip() for snapshot in snapshots]
        normalized = [text.casefold() for text in texts]

        missing_count = sum(1 for text in normalized if text == "missing value")
        if missing_count / len(normalized) >= 0.2:
            return True

        short_count = sum(1 for text in texts if len(text) <= 2)
        if short_count / len(texts) >= 0.6:
            return True

        noise_markers = (
            "长按 ⌘Q 退出微信",
            "退出微信",
        )

        if len(snapshots) <= 2:
            return any(marker in text for marker in noise_markers for text in texts)

        return False

    def _run_script(self, script_path: Path, args: list[str]) -> str:
        if not script_path.exists():
            self._logger.error("script not found: %s", script_path)
            return ""

        command = ["osascript", str(script_path), *args]
        return self._run_command_with_output(command, timeout_seconds=self._timeout_seconds)

    def _run_command(self, command: list[str], timeout_seconds: int) -> bool:
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self._logger.warning("command timed out: %s", " ".join(command))
            return False

        if result.returncode != 0:
            self._logger.warning(
                "command failed (%s): %s",
                result.returncode,
                result.stderr.strip() or result.stdout.strip(),
            )
            return False

        return True

    def _run_command_with_output(self, command: list[str], timeout_seconds: int) -> str:
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self._logger.error("command timed out: %s", " ".join(command))
            return ""

        stdout = result.stdout.strip()
        stderr = result.stderr.strip()

        if result.returncode != 0:
            self._logger.warning(
                "command failed (%s): %s",
                result.returncode,
                stderr or stdout,
            )
            return ""

        return stdout
