from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from .agent import CheckinAgent
from .backends import (
    AppleScriptBackend,
    AppleScriptPaths,
    LocalDBMessageFetcher,
    LocalDBPaths,
)
from .config import LocationConfig, RulesConfig, load_location_config, load_rules_config
from .database import StateStore
from .location import build_location_provider
from .logging_utils import build_logger


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Mac-local WeChat checkin assistant")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="start agent")
    run_parser.add_argument("--config-dir", default="config")
    run_parser.add_argument("--scripts-dir", default="scripts")
    run_parser.add_argument("--state-db", default="data/state.sqlite")
    run_parser.add_argument("--log-file", default="logs/agent.log")
    run_parser.add_argument("--once", action="store_true", help="run one poll cycle")

    doctor_parser = subparsers.add_parser("doctor", help="check environment")
    doctor_parser.add_argument("--scripts-dir", default="scripts")
    doctor_parser.add_argument("--config-dir", default="config")

    warmup_parser = subparsers.add_parser(
        "db-key-warmup",
        help="auto-click WeChat session list to warm up in-memory data for db key scan",
    )
    warmup_parser.add_argument("--scripts-dir", default="scripts")
    warmup_parser.add_argument("--steps", type=int, default=60)
    warmup_parser.add_argument("--dwell-seconds", type=float, default=0.25)
    warmup_parser.add_argument("--start-delay-seconds", type=float, default=0.6)

    snapshot_parser = subparsers.add_parser(
        "snapshot-debug", help="print current captured lines for debugging"
    )
    snapshot_parser.add_argument("--scripts-dir", default="scripts")
    snapshot_parser.add_argument("--group", required=True)
    snapshot_parser.add_argument("--limit", type=int, default=20)
    snapshot_parser.add_argument("--ocr-fallback-enabled", action="store_true")
    snapshot_parser.add_argument(
        "--source",
        choices=("auto", "ui", "db"),
        default="auto",
        help="capture source: ui(ax/ocr), db(local decrypted db), or auto",
    )
    snapshot_parser.add_argument("--prefer-ui", action="store_true")
    snapshot_parser.add_argument("--decrypt-repo-dir", default="wechat-db-decrypt-macos")
    snapshot_parser.add_argument("--decrypted-dir", default="")
    snapshot_parser.add_argument("--keys-file", default="")
    snapshot_parser.add_argument("--db-auto-decrypt", action="store_true")

    db_debug_parser = subparsers.add_parser("db-debug", help="inspect local db capture channel")
    db_debug_parser.add_argument("--group", default="")
    db_debug_parser.add_argument("--limit", type=int, default=20)
    db_debug_parser.add_argument("--list-sessions", action="store_true")
    db_debug_parser.add_argument("--sessions-limit", type=int, default=30)
    db_debug_parser.add_argument("--query", default="")
    db_debug_parser.add_argument("--decrypt-repo-dir", default="wechat-db-decrypt-macos")
    db_debug_parser.add_argument("--decrypted-dir", default="")
    db_debug_parser.add_argument("--keys-file", default="")
    db_debug_parser.add_argument("--db-auto-decrypt", action="store_true")

    db_prepare_parser = subparsers.add_parser(
        "db-prepare", help="try prepare db channel (key scan + decrypt)"
    )
    db_prepare_parser.add_argument("--scripts-dir", default="scripts")
    db_prepare_parser.add_argument("--decrypt-repo-dir", default="wechat-db-decrypt-macos")
    db_prepare_parser.add_argument("--decrypted-dir", default="")
    db_prepare_parser.add_argument("--keys-file", default="")
    db_prepare_parser.add_argument("--skip-key-scan", action="store_true")
    db_prepare_parser.add_argument("--skip-decrypt", action="store_true")
    db_prepare_parser.add_argument("--skip-session-warmup", action="store_true")
    db_prepare_parser.add_argument("--warmup-steps", type=int, default=60)
    db_prepare_parser.add_argument("--warmup-dwell-seconds", type=float, default=0.25)
    db_prepare_parser.add_argument("--warmup-start-delay-seconds", type=float, default=0.6)
    db_prepare_parser.add_argument("--scan-timeout", type=int, default=300)
    db_prepare_parser.add_argument("--decrypt-timeout", type=int, default=300)

    return parser.parse_args()


def _build_script_paths(scripts_dir: Path) -> AppleScriptPaths:
    return AppleScriptPaths(
        snapshot_script=scripts_dir / "snapshot_wechat.scpt",
        open_group_script=scripts_dir / "open_target_group.scpt",
        notify_script=scripts_dir / "notify_hit.scpt",
        alarm_script=scripts_dir / "set_alarm_now.scpt",
        main_window_bounds_script=scripts_dir / "get_main_wechat_window_bounds.scpt",
        ocr_script=scripts_dir / "ocr_text.swift",
        window_id_script=scripts_dir / "get_wechat_window_id.swift",
    )


def _build_local_db_paths(
    repo_dir_raw: str,
    decrypted_dir_raw: str,
    keys_file_raw: str,
) -> LocalDBPaths:
    repo_dir = Path(repo_dir_raw).expanduser()
    if not repo_dir.is_absolute():
        repo_dir = (Path.cwd() / repo_dir).resolve()

    if decrypted_dir_raw.strip():
        decrypted_dir = Path(decrypted_dir_raw).expanduser()
        if not decrypted_dir.is_absolute():
            decrypted_dir = (repo_dir / decrypted_dir).resolve()
    else:
        decrypted_dir = (repo_dir / "decrypted").resolve()

    if keys_file_raw.strip():
        keys_file = Path(keys_file_raw).expanduser()
        if not keys_file.is_absolute():
            keys_file = (repo_dir / keys_file).resolve()
    else:
        keys_file = (repo_dir / "wechat_keys.json").resolve()

    return LocalDBPaths(
        repo_dir=repo_dir,
        decrypted_dir=decrypted_dir,
        keys_file=keys_file,
        decrypt_script=(repo_dir / "decrypt_db.py").resolve(),
    )


def _build_local_db_fetcher_from_rules(rules: RulesConfig) -> LocalDBMessageFetcher:
    paths = _build_local_db_paths(
        repo_dir_raw=rules.db_decrypt_repo_dir,
        decrypted_dir_raw=rules.db_decrypted_dir,
        keys_file_raw=rules.db_keys_file,
    )
    return LocalDBMessageFetcher(
        paths=paths,
        auto_decrypt=rules.db_auto_decrypt,
        python_bin=sys.executable,
    )


def _tail_text(text: str, max_lines: int = 12) -> str:
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    return "\n".join(lines[-max_lines:])


def _run_command_with_text(
    command: list[str],
    timeout_seconds: int,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, object]:
    try:
        result = subprocess.run(
            command,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "ok": False,
            "returncode": -1,
            "stdout_tail": _tail_text(exc.stdout or ""),
            "stderr_tail": _tail_text(exc.stderr or ""),
            "error": "timeout",
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "returncode": -1,
            "stdout_tail": "",
            "stderr_tail": "",
            "error": str(exc),
        }

    return {
        "ok": result.returncode == 0,
        "returncode": result.returncode,
        "stdout_tail": _tail_text(result.stdout),
        "stderr_tail": _tail_text(result.stderr),
        "error": "",
    }


def _get_lldb_python_path() -> str:
    result = _run_command_with_text(["/usr/bin/lldb", "-P"], timeout_seconds=6)
    if not result["ok"]:
        return ""
    return str(result["stdout_tail"]).splitlines()[-1].strip()


def _db_runtime_report() -> dict[str, object]:
    sip_status = _run_command_with_text(["csrutil", "status"], timeout_seconds=6)
    sip_text = str(sip_status.get("stdout_tail", "") or sip_status.get("stderr_tail", ""))
    lldb_python_path = _get_lldb_python_path()

    lldb_import = {"ok": False}
    if lldb_python_path:
        env = os.environ.copy()
        env["PYTHONPATH"] = (
            f"{lldb_python_path}:{env.get('PYTHONPATH', '')}"
            if env.get("PYTHONPATH")
            else lldb_python_path
        )
        lldb_import = _run_command_with_text(
            ["/usr/bin/python3", "-c", "import lldb; print('ok')"],
            timeout_seconds=8,
            env=env,
        )

    wechat_root = Path.home() / "Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files"
    db_storage_candidates = []
    if wechat_root.exists():
        db_storage_candidates = [
            str(path)
            for path in sorted(wechat_root.glob("*/db_storage"))
            if path.is_dir()
        ]

    return {
        "sqlcipher_found": bool(shutil.which("sqlcipher") or Path("/opt/homebrew/opt/sqlcipher/bin/sqlcipher").exists()),
        "lldb_found": bool(shutil.which("lldb")),
        "lldb_python_path": lldb_python_path,
        "lldb_python_import_ok": bool(lldb_import.get("ok")),
        "sip_status": sip_text,
        "sip_disabled": "disabled" in sip_text.casefold(),
        "db_storage_candidates": db_storage_candidates,
    }


def run_agent(args: argparse.Namespace) -> int:
    config_dir = Path(args.config_dir)
    scripts_dir = Path(args.scripts_dir)
    state_db_path = Path(args.state_db)
    log_file_path = Path(args.log_file)

    rules_config: RulesConfig = load_rules_config(config_dir / "rules.yaml")
    location_config: LocationConfig = load_location_config(config_dir / "location.yaml")

    logger = build_logger(log_file_path)
    logger.info("loaded rules for group: %s", rules_config.target_group)

    db_fetcher = _build_local_db_fetcher_from_rules(rules_config)
    backend = AppleScriptBackend(
        _build_script_paths(scripts_dir),
        ocr_fallback_enabled=rules_config.ocr_fallback_enabled,
        background_capture_enabled=rules_config.background_capture_enabled,
        switch_group_if_mismatch=rules_config.switch_group_if_mismatch,
        db_capture_enabled=rules_config.db_capture_enabled,
        db_capture_preferred=rules_config.db_capture_preferred,
        db_fetcher=db_fetcher,
    )
    location_provider = build_location_provider(location_config)

    state_store = StateStore(state_db_path)
    agent = CheckinAgent(
        rules_config=rules_config,
        backend=backend,
        state_store=state_store,
        location_provider=location_provider,
        logger=logger,
    )

    try:
        if args.once:
            result = agent.run_once()
            logger.info(
                "run-once finished, hit=%s deduped=%s",
                bool(result.hit_event),
                result.deduped,
            )
        else:
            agent.run_forever()
    finally:
        state_store.close()

    return 0


def run_doctor(args: argparse.Namespace) -> int:
    scripts_dir = Path(args.scripts_dir)
    config_dir = Path(args.config_dir)
    db_report: dict[str, object] = {}
    rules_load_error = ""
    if (config_dir / "rules.yaml").exists():
        try:
            rules = load_rules_config(config_dir / "rules.yaml")
            db_report = _build_local_db_fetcher_from_rules(rules).diagnostics()
        except Exception as exc:  # noqa: BLE001
            rules_load_error = str(exc)

    report = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "macos_version": platform.mac_ver()[0],
        "osascript_found": bool(shutil.which("osascript")),
        "hammerspoon_found": bool(shutil.which("hs")),
        "scripts": {
            "snapshot_wechat.scpt": (scripts_dir / "snapshot_wechat.scpt").exists(),
            "open_target_group.scpt": (scripts_dir / "open_target_group.scpt").exists(),
            "notify_hit.scpt": (scripts_dir / "notify_hit.scpt").exists(),
            "set_alarm_now.scpt": (scripts_dir / "set_alarm_now.scpt").exists(),
            "warmup_wechat_sessions.scpt": (scripts_dir / "warmup_wechat_sessions.scpt").exists(),
            "get_main_wechat_window_bounds.scpt": (
                scripts_dir / "get_main_wechat_window_bounds.scpt"
            ).exists(),
            "ocr_text.swift": (scripts_dir / "ocr_text.swift").exists(),
            "get_wechat_window_id.swift": (scripts_dir / "get_wechat_window_id.swift").exists(),
        },
        "db": db_report,
        "db_runtime": _db_runtime_report(),
        "rules_load_error": rules_load_error,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def run_snapshot_debug(args: argparse.Namespace) -> int:
    scripts_dir = Path(args.scripts_dir)
    db_paths = _build_local_db_paths(
        repo_dir_raw=args.decrypt_repo_dir,
        decrypted_dir_raw=args.decrypted_dir,
        keys_file_raw=args.keys_file,
    )
    db_fetcher = LocalDBMessageFetcher(
        paths=db_paths,
        auto_decrypt=bool(args.db_auto_decrypt),
        python_bin=sys.executable,
    )

    source = str(args.source)
    db_enabled = source in {"db", "auto"}
    ocr_enabled = bool(args.ocr_fallback_enabled) and source in {"ui", "auto"}

    backend = AppleScriptBackend(
        _build_script_paths(scripts_dir),
        ocr_fallback_enabled=ocr_enabled,
        background_capture_enabled=source != "db",
        switch_group_if_mismatch=False,
        db_capture_enabled=db_enabled,
        db_capture_preferred=source == "db" or (source == "auto" and not bool(args.prefer_ui)),
        db_fetcher=db_fetcher,
        ui_capture_enabled=source != "db",
    )
    snapshots = backend.snapshot_messages(target_group=args.group, limit=max(args.limit, 1))
    payload: dict[str, object] = {
        "source": source,
        "db_diagnostics": db_fetcher.diagnostics() if db_enabled else {},
        "messages": [
            {
                "group_name": item.group_name,
                "message_text": item.message_text,
                "message_id_hint": item.message_id_hint,
                "seen_at": item.seen_at.isoformat(),
            }
            for item in snapshots
        ],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def run_db_key_warmup(args: argparse.Namespace) -> int:
    scripts_dir = Path(args.scripts_dir)
    warmup_script = scripts_dir / "warmup_wechat_sessions.scpt"
    if not warmup_script.exists():
        payload = {
            "ok": False,
            "error": f"warmup script not found: {warmup_script}",
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1

    steps = max(int(args.steps), 1)
    dwell_seconds = max(float(args.dwell_seconds), 0.05)
    start_delay_seconds = max(float(args.start_delay_seconds), 0.0)
    timeout_seconds = max(int(steps * (dwell_seconds * 2.2 + 0.1) + start_delay_seconds + 8), 20)

    result = _run_command_with_text(
        [
            "osascript",
            str(warmup_script),
            str(steps),
            f"{dwell_seconds:.2f}",
            f"{start_delay_seconds:.2f}",
        ],
        timeout_seconds=timeout_seconds,
    )
    payload = {
        "ok": bool(result.get("ok")),
        "steps": steps,
        "dwell_seconds": dwell_seconds,
        "start_delay_seconds": start_delay_seconds,
        "returncode": result.get("returncode", -1),
        "stdout_tail": result.get("stdout_tail", ""),
        "stderr_tail": result.get("stderr_tail", ""),
        "error": result.get("error", ""),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if bool(result.get("ok")) else 1


def run_db_debug(args: argparse.Namespace) -> int:
    db_paths = _build_local_db_paths(
        repo_dir_raw=args.decrypt_repo_dir,
        decrypted_dir_raw=args.decrypted_dir,
        keys_file_raw=args.keys_file,
    )
    fetcher = LocalDBMessageFetcher(
        paths=db_paths,
        auto_decrypt=bool(args.db_auto_decrypt),
        python_bin=sys.executable,
    )

    payload: dict[str, object] = {
        "diagnostics": fetcher.diagnostics(),
        "runtime": _db_runtime_report(),
    }

    if bool(args.list_sessions):
        payload["sessions"] = fetcher.list_sessions(
            limit=max(int(args.sessions_limit), 1),
            query=str(args.query),
        )

    group_name = str(args.group).strip()
    if group_name:
        snapshots = fetcher.snapshot_messages(
            target_group=group_name,
            limit=max(int(args.limit), 1),
        )
        payload["messages"] = [
            {
                "group_name": item.group_name,
                "message_text": item.message_text,
                "message_id_hint": item.message_id_hint,
                "seen_at": item.seen_at.isoformat(),
            }
            for item in snapshots
        ]

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def run_db_prepare(args: argparse.Namespace) -> int:
    db_paths = _build_local_db_paths(
        repo_dir_raw=args.decrypt_repo_dir,
        decrypted_dir_raw=args.decrypted_dir,
        keys_file_raw=args.keys_file,
    )
    fetcher = LocalDBMessageFetcher(
        paths=db_paths,
        auto_decrypt=False,
        python_bin=sys.executable,
    )

    report: dict[str, object] = {
        "before": fetcher.diagnostics(),
        "runtime": _db_runtime_report(),
        "steps": [],
    }

    keys_exists = db_paths.keys_file.exists()
    if not bool(args.skip_key_scan) and not keys_exists:
        if not bool(args.skip_session_warmup):
            warmup_script = Path(args.scripts_dir) / "warmup_wechat_sessions.scpt"
            if warmup_script.exists():
                warmup_step = _run_command_with_text(
                    [
                        "osascript",
                        str(warmup_script),
                        str(max(int(args.warmup_steps), 1)),
                        f"{max(float(args.warmup_dwell_seconds), 0.05):.2f}",
                        f"{max(float(args.warmup_start_delay_seconds), 0.0):.2f}",
                    ],
                    timeout_seconds=max(int(args.scan_timeout), 10),
                )
                warmup_step["step"] = "session_warmup"
                report["steps"].append(warmup_step)
            else:
                report["steps"].append(
                    {
                        "step": "session_warmup",
                        "ok": False,
                        "returncode": -1,
                        "stdout_tail": "",
                        "stderr_tail": "",
                        "error": f"script_not_found:{warmup_script}",
                    }
                )

        lldb_python_path = _get_lldb_python_path()
        env = os.environ.copy()
        if lldb_python_path:
            env["PYTHONPATH"] = (
                f"{lldb_python_path}:{env.get('PYTHONPATH', '')}"
                if env.get("PYTHONPATH")
                else lldb_python_path
            )
        key_scan_script = db_paths.repo_dir / "find_key_memscan.py"
        step_result = _run_command_with_text(
            ["/usr/bin/python3", str(key_scan_script)],
            timeout_seconds=max(int(args.scan_timeout), 10),
            cwd=db_paths.repo_dir,
            env=env,
        )
        step_result["step"] = "key_scan"
        report["steps"].append(step_result)
        keys_exists = db_paths.keys_file.exists()

    if not bool(args.skip_decrypt) and keys_exists:
        step_result = _run_command_with_text(
            [
                sys.executable,
                str(db_paths.decrypt_script),
                "--keys",
                str(db_paths.keys_file),
                "--output",
                str(db_paths.decrypted_dir),
            ],
            timeout_seconds=max(int(args.decrypt_timeout), 10),
            cwd=db_paths.repo_dir,
        )
        step_result["step"] = "decrypt"
        report["steps"].append(step_result)
    elif not keys_exists:
        report["steps"].append(
            {
                "step": "decrypt",
                "ok": False,
                "returncode": -1,
                "stdout_tail": "",
                "stderr_tail": "",
                "error": "keys_file_missing",
            }
        )

    report["after"] = fetcher.diagnostics()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    args = parse_args()
    if args.command == "run":
        return run_agent(args)
    if args.command == "doctor":
        return run_doctor(args)
    if args.command == "db-key-warmup":
        return run_db_key_warmup(args)
    if args.command == "snapshot-debug":
        return run_snapshot_debug(args)
    if args.command == "db-debug":
        return run_db_debug(args)
    if args.command == "db-prepare":
        return run_db_prepare(args)
    raise ValueError(f"unsupported command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
