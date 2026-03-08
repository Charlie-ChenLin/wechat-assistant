from __future__ import annotations

import hashlib
import importlib
import html
import json
import logging
import re
import sqlite3
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ..models import MessageSnapshot, utc_now


MSG_TYPE_MAP: dict[int, str] = {
    1: "text",
    3: "image",
    34: "voice",
    42: "card",
    43: "video",
    47: "emoji",
    48: "location",
    49: "link/file",
    50: "call",
    10000: "system",
    10002: "revoke",
}
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


@dataclass(slots=True)
class LocalDBPaths:
    repo_dir: Path
    decrypted_dir: Path
    keys_file: Path
    decrypt_script: Path


@dataclass(slots=True)
class SessionInfo:
    username: str
    display_name: str
    sort_timestamp: int


class LocalDBMessageFetcher:
    def __init__(
        self,
        paths: LocalDBPaths,
        auto_decrypt: bool = False,
        python_bin: str = "python3",
        cache_ttl_seconds: int = 30,
    ):
        self._paths = paths
        self._auto_decrypt = auto_decrypt
        self._python_bin = python_bin
        self._cache_ttl_seconds = cache_ttl_seconds
        self._logger = logging.getLogger("wechat_checkin_assistant.localdb")
        self._contacts: dict[str, str] = {}
        self._sessions: list[SessionInfo] = []
        self._session_usernames: list[str] = []
        self._username_to_db: dict[str, Path] = {}
        self._sender_display_cache: dict[tuple[str, int], str] = {}
        self._cache_loaded_at = 0.0

    def snapshot_messages(self, target_group: str, limit: int) -> list[MessageSnapshot]:
        if limit < 1:
            return []

        if not self._ensure_decrypted_ready():
            return []

        self._refresh_cache_if_needed()

        username = self._resolve_username(target_group)
        if not username:
            self._logger.warning("local db resolve group failed: %s", target_group)
            return []

        db_path = self._username_to_db.get(username)
        if db_path is None:
            self._logger.warning("local db table missing for user: %s", username)
            return []

        rows = self._query_recent_rows(db_path, username, limit)
        if not rows:
            return []

        snapshots: list[MessageSnapshot] = []
        is_group = "@chatroom" in username
        for local_id, local_type, create_time, sender_id, message_content, source in rows:
            message_text = self._format_message_text(
                message_content=message_content,
                source_content=source,
                local_type=int(local_type),
                is_group=is_group,
                db_path=db_path,
                sender_id=sender_id,
            )
            if not message_text:
                continue
            snapshots.append(
                MessageSnapshot(
                    group_name=target_group,
                    message_text=message_text,
                    message_id_hint=f"db-{username}-{int(local_id)}",
                    seen_at=self._to_seen_at(create_time),
                )
            )

        return snapshots

    def list_sessions(self, limit: int = 20, query: str = "") -> list[dict[str, object]]:
        if limit < 1:
            return []

        if not self._ensure_decrypted_ready():
            return []

        self._refresh_cache_if_needed()
        query_fold = query.strip().casefold()

        sessions: list[dict[str, object]] = []
        seen_usernames: set[str] = set()
        for session in self._sessions:
            username = session.username
            if username in seen_usernames:
                continue

            display_name = (session.display_name or self._contacts.get(username, username)).strip()
            if query_fold:
                if query_fold not in username.casefold() and query_fold not in display_name.casefold():
                    continue

            sessions.append(
                {
                    "username": username,
                    "display_name": display_name,
                    "is_group": "@chatroom" in username,
                    "has_messages": username in self._username_to_db,
                    "sort_timestamp": session.sort_timestamp,
                }
            )
            seen_usernames.add(username)
            if len(sessions) >= limit:
                return sessions

        for username in self._username_to_db:
            if username in seen_usernames:
                continue
            display_name = self._contacts.get(username, username)
            if query_fold:
                if query_fold not in username.casefold() and query_fold not in display_name.casefold():
                    continue
            sessions.append(
                {
                    "username": username,
                    "display_name": display_name,
                    "is_group": "@chatroom" in username,
                    "has_messages": True,
                    "sort_timestamp": 0,
                }
            )
            if len(sessions) >= limit:
                break

        return sessions

    def diagnostics(self) -> dict[str, object]:
        ready = self._has_message_dbs()
        if ready:
            self._refresh_cache_if_needed(force=True)
        return {
            "repo_dir": str(self._paths.repo_dir),
            "decrypted_dir": str(self._paths.decrypted_dir),
            "keys_file": str(self._paths.keys_file),
            "decrypt_script_exists": self._paths.decrypt_script.exists(),
            "keys_file_exists": self._paths.keys_file.exists(),
            "message_db_ready": ready,
            "known_contacts": len(self._contacts),
            "known_sessions": len(self._sessions),
            "known_name2id": len(self._username_to_db),
        }

    def decrypt_now(self) -> bool:
        return self._run_auto_decrypt()

    def _ensure_decrypted_ready(self) -> bool:
        if self._has_message_dbs():
            return True

        if not self._auto_decrypt:
            self._logger.warning(
                "decrypted databases not found (auto_decrypt=false): %s",
                self._paths.decrypted_dir,
            )
            return False

        return self._run_auto_decrypt()

    def _run_auto_decrypt(self) -> bool:
        if not self._paths.decrypt_script.exists():
            self._logger.error("decrypt script not found: %s", self._paths.decrypt_script)
            return False

        if not self._paths.keys_file.exists():
            self._logger.error("wechat keys file not found: %s", self._paths.keys_file)
            return False

        command = [
            self._python_bin,
            str(self._paths.decrypt_script),
            "--keys",
            str(self._paths.keys_file),
            "--output",
            str(self._paths.decrypted_dir),
        ]
        self._logger.info("running local db decrypt pipeline")
        try:
            result = subprocess.run(
                command,
                cwd=str(self._paths.repo_dir),
                capture_output=True,
                text=True,
                timeout=240,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self._logger.error("decrypt pipeline timed out")
            return False

        if result.returncode != 0:
            self._logger.error(
                "decrypt pipeline failed (%s): %s",
                result.returncode,
                result.stderr.strip() or result.stdout.strip(),
            )
            return False

        self._cache_loaded_at = 0.0
        return self._has_message_dbs()

    def _has_message_dbs(self) -> bool:
        msg_dir = self._paths.decrypted_dir / "message"
        if not msg_dir.exists():
            return False
        return any(re.match(r"^message_\d+\.db$", item.name) for item in msg_dir.iterdir())

    def _refresh_cache_if_needed(self, force: bool = False) -> None:
        if not force and (time.monotonic() - self._cache_loaded_at) < self._cache_ttl_seconds:
            return

        self._contacts = self._load_contacts()
        self._sessions = self._load_sessions()
        self._session_usernames = [item.username for item in self._sessions]
        self._username_to_db = self._collect_username_to_db()
        self._sender_display_cache = {}
        self._cache_loaded_at = time.monotonic()

    def _load_contacts(self) -> dict[str, str]:
        contact_db = self._paths.decrypted_dir / "contact" / "contact.db"
        if not contact_db.exists():
            return {}

        contacts: dict[str, str] = {}
        try:
            conn = sqlite3.connect(contact_db)
        except sqlite3.Error as exc:
            self._logger.warning("open contact.db failed: %s", exc)
            return {}

        try:
            tables = {"contact", "stranger"}
            for table in tables:
                if not self._table_exists(conn, table):
                    continue
                query = f"SELECT username, remark, nick_name FROM [{table}]"
                for username, remark, nick_name in conn.execute(query):
                    if not username:
                        continue
                    display_name = (remark or nick_name or username).strip()
                    if display_name:
                        contacts[str(username)] = display_name
        except sqlite3.Error as exc:
            self._logger.warning("read contact.db failed: %s", exc)
        finally:
            conn.close()

        return contacts

    def _load_sessions(self) -> list[SessionInfo]:
        session_db = self._paths.decrypted_dir / "session" / "session.db"
        if not session_db.exists():
            return []

        try:
            conn = sqlite3.connect(session_db)
        except sqlite3.Error:
            return []

        try:
            if not self._table_exists(conn, "SessionTable"):
                return []
            columns = self._table_columns(conn, "SessionTable")
            if "username" not in columns:
                return []

            order_col = "sort_timestamp" if "sort_timestamp" in columns else "last_timestamp"
            display_col = ""
            for candidate in ("display_name", "session_name", "name", "nickname", "chat_name"):
                if candidate in columns:
                    display_col = candidate
                    break

            select_columns = ["username"]
            if display_col:
                select_columns.append(display_col)
            select_columns.append(order_col)
            query = (
                f"SELECT {', '.join(f'[{col}]' for col in select_columns)} "
                "FROM SessionTable "
                "WHERE username IS NOT NULL AND username != '' "
                f"ORDER BY [{order_col}] DESC"
            )
            rows = conn.execute(query).fetchall()

            sessions: list[SessionInfo] = []
            seen: set[str] = set()
            for row in rows:
                if not row:
                    continue
                username = str(row[0]).strip()
                if not username or username in seen:
                    continue

                display_name = ""
                if display_col and len(row) >= 3:
                    display_name = str(row[1] or "").strip()
                    sort_raw = row[2]
                else:
                    sort_raw = row[1] if len(row) > 1 else 0

                if not display_name:
                    display_name = self._contacts.get(username, username)

                try:
                    sort_timestamp = int(sort_raw or 0)
                except (TypeError, ValueError):
                    sort_timestamp = 0

                sessions.append(
                    SessionInfo(
                        username=username,
                        display_name=display_name,
                        sort_timestamp=sort_timestamp,
                    )
                )
                seen.add(username)

            return sessions
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def _collect_username_to_db(self) -> dict[str, Path]:
        mapping: dict[str, Path] = {}
        for db_path in self._get_msg_dbs():
            try:
                conn = sqlite3.connect(db_path)
            except sqlite3.Error:
                continue

            try:
                if not self._table_exists(conn, "Name2Id"):
                    continue
                rows = conn.execute(
                    "SELECT user_name FROM Name2Id WHERE user_name != ''"
                ).fetchall()
                for row in rows:
                    username = str(row[0]).strip()
                    if not username:
                        continue
                    mapping.setdefault(username, db_path)
            except sqlite3.Error:
                continue
            finally:
                conn.close()

        return mapping

    def _resolve_username(self, target_group: str) -> str | None:
        group_name = target_group.strip()
        if not group_name:
            return None

        if group_name in self._username_to_db:
            return group_name
        if group_name in self._contacts:
            return group_name
        if group_name.startswith("wxid_") or "@chatroom" in group_name:
            return group_name

        target_fold = group_name.casefold()

        session_exact = [
            session.username
            for session in self._sessions
            if session.display_name.casefold() == target_fold
        ]
        if session_exact:
            return session_exact[0]

        exact_matches = [
            username
            for username, display_name in self._contacts.items()
            if display_name.casefold() == target_fold
        ]
        if exact_matches:
            return self._pick_latest_session(exact_matches)

        session_fuzzy = [
            session.username
            for session in self._sessions
            if target_fold in session.display_name.casefold()
        ]
        if session_fuzzy:
            return session_fuzzy[0]

        fuzzy_matches = [
            username
            for username, display_name in self._contacts.items()
            if target_fold in display_name.casefold()
        ]
        if fuzzy_matches:
            return self._pick_latest_session(fuzzy_matches)

        session_hits = [
            username
            for username in self._session_usernames
            if target_fold in username.casefold()
        ]
        if session_hits:
            return session_hits[0]

        return None

    def _pick_latest_session(self, usernames: list[str]) -> str:
        candidates = set(usernames)
        for username in self._session_usernames:
            if username in candidates:
                return username
        return usernames[0]

    def _query_recent_rows(
        self,
        db_path: Path,
        username: str,
        limit: int,
    ) -> list[tuple[object, object, object, object, object, object]]:
        table_name = self._username_to_table(username)
        try:
            conn = sqlite3.connect(db_path)
        except sqlite3.Error as exc:
            self._logger.warning("open message db failed: %s", exc)
            return []

        try:
            if not self._table_exists(conn, table_name):
                return []
            query = (
                f"SELECT local_id, local_type, create_time, real_sender_id, message_content, source "
                f"FROM [{table_name}] ORDER BY create_time DESC LIMIT ?"
            )
            rows = conn.execute(query, (int(limit),)).fetchall()
            return list(reversed(rows))
        except sqlite3.Error as exc:
            self._logger.warning("query message rows failed: %s", exc)
            return []
        finally:
            conn.close()

    def _format_message_text(
        self,
        message_content: object,
        source_content: object,
        local_type: int,
        is_group: bool,
        db_path: Path,
        sender_id: object,
    ) -> str:
        body = self._decode_content(message_content)
        source_text = self._decode_content(source_content)
        sender = self._resolve_sender_display_name(db_path=db_path, sender_id=sender_id)

        if is_group and body and ":\n" in body:
            sender_raw, body = body.split(":\n", 1)
            sender_from_body = self._contacts.get(sender_raw, sender_raw)
            sender = sender_from_body or sender
        body = self._normalize_text(body)
        source_text = self._normalize_text(source_text)

        # Mini program / app-card payload in WeChat DB is often zstd+XML.
        xml_title = self._extract_xml_title(body)
        source_display = self._extract_xml_tag(body, "sourcedisplayname")
        if not source_display:
            source_display = self._extract_xml_tag(source_text, "sourcedisplayname")
        if xml_title:
            if local_type == 49:
                content = f"[link/file] {xml_title}"
            else:
                content = f"{source_display}: {xml_title}" if source_display else xml_title
            return f"{sender}: {content}" if sender else content

        # Plain text/system messages: keep readable text only.
        if local_type in (1, 10000, 10002):
            if local_type in (10000, 10002):
                body = self._normalize_system_text(body)
            if not body or not self._is_readable_text(body):
                return ""
            return f"{sender}: {body}" if sender else body

        # App messages may carry an XML title we can extract (e.g. links/files/cards).
        if local_type == 49:
            title = self._extract_xml_title(body)
            if title and self._is_readable_text(title):
                return f"{sender}: [link/file] {title}" if sender else f"[link/file] {title}"
            return f"{sender}: [link/file]" if sender else "[link/file]"

        # For non-text media types, avoid dumping binary-like payload into notification pipeline.
        msg_type = MSG_TYPE_MAP.get(local_type, f"type:{local_type}")
        return f"{sender}: [{msg_type}]" if sender else f"[{msg_type}]"

    def _resolve_sender_display_name(self, db_path: Path, sender_id: object) -> str:
        try:
            sender_id_int = int(sender_id)
        except (TypeError, ValueError):
            return ""
        if sender_id_int <= 0:
            return ""

        cache_key = (str(db_path), sender_id_int)
        if cache_key in self._sender_display_cache:
            return self._sender_display_cache[cache_key]

        username = self._lookup_username_by_sender_id(db_path=db_path, sender_id=sender_id_int)
        if not username:
            self._sender_display_cache[cache_key] = ""
            return ""

        display_name = self._contacts.get(username, username)
        self._sender_display_cache[cache_key] = display_name
        return display_name

    @staticmethod
    def _lookup_username_by_sender_id(db_path: Path, sender_id: int) -> str:
        try:
            conn = sqlite3.connect(db_path)
        except sqlite3.Error:
            return ""

        try:
            row = conn.execute(
                "SELECT user_name FROM Name2Id WHERE rowid = ? LIMIT 1",
                (sender_id,),
            ).fetchone()
            if not row:
                return ""
            return str(row[0] or "").strip()
        except sqlite3.Error:
            return ""
        finally:
            conn.close()

    @staticmethod
    def _decode_content(message_content: object) -> str:
        if message_content is None:
            return ""
        if isinstance(message_content, bytes):
            data = bytes(message_content)
            if data.startswith(ZSTD_MAGIC):
                decompressed = LocalDBMessageFetcher._decompress_zstd(data)
                if decompressed is not None:
                    data = decompressed
            try:
                return data.decode("utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                return ""
        return str(message_content)

    @staticmethod
    def _normalize_text(text: str) -> str:
        return " ".join(text.strip().split())

    @staticmethod
    def _extract_xml_title(text: str) -> str:
        if not text:
            return ""
        patterns = (
            r"<title><!\[CDATA\[(.*?)\]\]></title>",
            r"<title>(.*?)</title>",
        )
        for pattern in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE | re.DOTALL)
            if not match:
                continue
            return " ".join((match.group(1) or "").strip().split())
        return ""

    @staticmethod
    def _extract_xml_tag(text: str, tag: str) -> str:
        if not text or not tag:
            return ""
        patterns = (
            rf"<{tag}><!\[CDATA\[(.*?)\]\]></{tag}>",
            rf"<{tag}>(.*?)</{tag}>",
        )
        for pattern in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE | re.DOTALL)
            if not match:
                continue
            return " ".join((match.group(1) or "").strip().split())
        return ""

    @staticmethod
    def _normalize_system_text(text: str) -> str:
        if not text:
            return ""
        lowered = text.casefold()
        if "<sysmsg" in lowered:
            content = LocalDBMessageFetcher._extract_xml_tag(text, "content")
            if content:
                return html.unescape(content)
            return ""
        return text

    @staticmethod
    def _is_readable_text(text: str) -> bool:
        if not text:
            return False

        total = len(text)
        if total == 0:
            return False

        replacement_count = text.count("\ufffd")
        control_count = sum(
            1
            for ch in text
            if ord(ch) < 32 and ch not in ("\n", "\r", "\t")
        )
        printable_count = sum(
            1
            for ch in text
            if ch.isprintable() and ch != "\ufffd"
        )

        replacement_ratio = replacement_count / total
        control_ratio = control_count / total
        printable_ratio = printable_count / total

        if replacement_ratio > 0.1:
            return False
        if control_ratio > 0.08:
            return False
        if printable_ratio < 0.7:
            return False
        return True

    @staticmethod
    def _decompress_zstd(data: bytes) -> bytes | None:
        # Prefer python zstandard when available.
        try:
            zstd = importlib.import_module("zstandard")
            dctx = zstd.ZstdDecompressor()
            return dctx.decompress(data)
        except Exception:  # noqa: BLE001
            pass

        # Fallback to CLI if installed.
        try:
            result = subprocess.run(
                ["zstd", "-d", "--stdout", "--quiet"],
                input=data,
                capture_output=True,
                timeout=3,
                check=False,
            )
        except Exception:  # noqa: BLE001
            return None
        if result.returncode != 0:
            return None
        return result.stdout

    @staticmethod
    def _to_seen_at(create_time: object) -> datetime:
        if create_time is None:
            return utc_now()
        try:
            epoch = float(create_time)
        except (TypeError, ValueError):
            return utc_now()

        if epoch > 10_000_000_000:
            epoch = epoch / 1000.0
        if epoch <= 0:
            return utc_now()

        try:
            return datetime.fromtimestamp(epoch, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return utc_now()

    def _get_msg_dbs(self) -> list[Path]:
        msg_dir = self._paths.decrypted_dir / "message"
        if not msg_dir.exists():
            return []
        dbs = [item for item in msg_dir.iterdir() if re.match(r"^message_\d+\.db$", item.name)]
        return sorted(dbs, key=lambda path: path.name)

    @staticmethod
    def _username_to_table(username: str) -> str:
        digest = hashlib.md5(username.encode("utf-8")).hexdigest()
        return f"Msg_{digest}"

    @staticmethod
    def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        return row is not None

    @staticmethod
    def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
        try:
            rows = conn.execute(f"PRAGMA table_info([{table_name}])").fetchall()
        except sqlite3.Error:
            return set()
        return {str(row[1]) for row in rows if len(row) > 1 and row[1]}

    def diagnostics_json(self) -> str:
        return json.dumps(self.diagnostics(), ensure_ascii=False)
