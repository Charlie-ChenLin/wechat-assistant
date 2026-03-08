from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from wechat_checkin_assistant.backends.local_db_fetcher import LocalDBMessageFetcher, LocalDBPaths


def _prepare_minimal_decrypted_tree(base_dir: Path) -> tuple[Path, str]:
    decrypted_dir = base_dir / "decrypted"
    (decrypted_dir / "contact").mkdir(parents=True, exist_ok=True)
    (decrypted_dir / "session").mkdir(parents=True, exist_ok=True)
    (decrypted_dir / "message").mkdir(parents=True, exist_ok=True)

    target_username = "123456@chatroom"
    sender_username = "wxid_sender"

    contact_db = decrypted_dir / "contact" / "contact.db"
    conn = sqlite3.connect(contact_db)
    conn.executescript(
        """
        CREATE TABLE contact (
          username TEXT,
          remark TEXT,
          nick_name TEXT
        );
        CREATE TABLE stranger (
          username TEXT,
          remark TEXT,
          nick_name TEXT
        );
        """
    )
    conn.execute(
        "INSERT INTO contact(username, remark, nick_name) VALUES (?, ?, ?)",
        (target_username, "", "新时代中国特色社会主义理论与实践"),
    )
    conn.execute(
        "INSERT INTO contact(username, remark, nick_name) VALUES (?, ?, ?)",
        (sender_username, "", "张三"),
    )
    conn.commit()
    conn.close()

    session_db = decrypted_dir / "session" / "session.db"
    conn = sqlite3.connect(session_db)
    conn.executescript(
        """
        CREATE TABLE SessionTable (
          username TEXT,
          display_name TEXT,
          sort_timestamp INTEGER,
          last_timestamp INTEGER
        );
        """
    )
    conn.execute(
        "INSERT INTO SessionTable(username, display_name, sort_timestamp, last_timestamp) "
        "VALUES (?, ?, ?, ?)",
        (target_username, "新时代中国特色社会主义理论与实践", 200, 200),
    )
    conn.commit()
    conn.close()

    message_db = decrypted_dir / "message" / "message_0.db"
    table_name = "Msg_" + hashlib.md5(target_username.encode("utf-8")).hexdigest()
    conn = sqlite3.connect(message_db)
    conn.executescript(
        f"""
        CREATE TABLE Name2Id (
          user_name TEXT
        );
        CREATE TABLE [{table_name}] (
          local_id INTEGER,
          local_type INTEGER,
          create_time INTEGER,
          real_sender_id INTEGER,
          message_content TEXT,
          source TEXT
        );
        """
    )
    conn.execute("INSERT INTO Name2Id(user_name) VALUES (?)", (target_username,))
    conn.execute("INSERT INTO Name2Id(user_name) VALUES (?)", (sender_username,))
    conn.execute(
        f"INSERT INTO [{table_name}]"
        "(local_id, local_type, create_time, real_sender_id, message_content, source)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (1, 1, 1741392000, 2, "wxid_sender:\n群签到助手 发起签到", ""),
    )
    conn.execute(
        f"INSERT INTO [{table_name}]"
        "(local_id, local_type, create_time, real_sender_id, message_content, source)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (2, 1, 1741392060, 2, "wxid_sender:\n第二条普通消息", ""),
    )
    conn.commit()
    conn.close()

    return decrypted_dir, target_username


def test_local_db_fetcher_reads_recent_group_messages(tmp_path: Path) -> None:
    repo_dir = tmp_path / "wechat-db-decrypt-macos"
    repo_dir.mkdir(parents=True, exist_ok=True)
    decrypted_dir, _target_username = _prepare_minimal_decrypted_tree(repo_dir)

    fetcher = LocalDBMessageFetcher(
        paths=LocalDBPaths(
            repo_dir=repo_dir,
            decrypted_dir=decrypted_dir,
            keys_file=repo_dir / "wechat_keys.json",
            decrypt_script=repo_dir / "decrypt_db.py",
        ),
        auto_decrypt=False,
    )

    snapshots = fetcher.snapshot_messages("新时代中国特色社会主义理论与实践", limit=10)

    assert len(snapshots) == 2
    assert snapshots[0].message_id_hint.startswith("db-")
    assert "张三" in snapshots[0].message_text
    assert "群签到助手" in snapshots[0].message_text
    assert snapshots[1].message_text.endswith("第二条普通消息")


def test_local_db_fetcher_returns_empty_when_group_not_found(tmp_path: Path) -> None:
    repo_dir = tmp_path / "wechat-db-decrypt-macos"
    repo_dir.mkdir(parents=True, exist_ok=True)
    decrypted_dir, _target_username = _prepare_minimal_decrypted_tree(repo_dir)

    fetcher = LocalDBMessageFetcher(
        paths=LocalDBPaths(
            repo_dir=repo_dir,
            decrypted_dir=decrypted_dir,
            keys_file=repo_dir / "wechat_keys.json",
            decrypt_script=repo_dir / "decrypt_db.py",
        ),
        auto_decrypt=False,
    )

    snapshots = fetcher.snapshot_messages("不存在的群聊", limit=10)
    assert snapshots == []


def test_local_db_fetcher_lists_sessions(tmp_path: Path) -> None:
    repo_dir = tmp_path / "wechat-db-decrypt-macos"
    repo_dir.mkdir(parents=True, exist_ok=True)
    decrypted_dir, target_username = _prepare_minimal_decrypted_tree(repo_dir)

    fetcher = LocalDBMessageFetcher(
        paths=LocalDBPaths(
            repo_dir=repo_dir,
            decrypted_dir=decrypted_dir,
            keys_file=repo_dir / "wechat_keys.json",
            decrypt_script=repo_dir / "decrypt_db.py",
        ),
        auto_decrypt=False,
    )

    sessions = fetcher.list_sessions(limit=10, query="新时代")
    assert len(sessions) == 1
    assert sessions[0]["username"] == target_username
    assert sessions[0]["display_name"] == "新时代中国特色社会主义理论与实践"
    assert sessions[0]["has_messages"] is True


def test_local_db_fetcher_sanitizes_binary_non_text_payload(tmp_path: Path) -> None:
    repo_dir = tmp_path / "wechat-db-decrypt-macos"
    repo_dir.mkdir(parents=True, exist_ok=True)
    decrypted_dir, _target_username = _prepare_minimal_decrypted_tree(repo_dir)

    fetcher = LocalDBMessageFetcher(
        paths=LocalDBPaths(
            repo_dir=repo_dir,
            decrypted_dir=decrypted_dir,
            keys_file=repo_dir / "wechat_keys.json",
            decrypt_script=repo_dir / "decrypt_db.py",
        ),
        auto_decrypt=False,
    )

    text = fetcher._format_message_text(
        message_content="abc\u0001\u0002\ufffd\ufffd",
        source_content="",
        local_type=3,
        is_group=False,
        db_path=decrypted_dir / "message" / "message_0.db",
        sender_id=0,
    )
    assert text == "[image]"


def test_local_db_fetcher_extracts_link_title(tmp_path: Path) -> None:
    repo_dir = tmp_path / "wechat-db-decrypt-macos"
    repo_dir.mkdir(parents=True, exist_ok=True)
    decrypted_dir, _target_username = _prepare_minimal_decrypted_tree(repo_dir)

    fetcher = LocalDBMessageFetcher(
        paths=LocalDBPaths(
            repo_dir=repo_dir,
            decrypted_dir=decrypted_dir,
            keys_file=repo_dir / "wechat_keys.json",
            decrypt_script=repo_dir / "decrypt_db.py",
        ),
        auto_decrypt=False,
    )

    xml = "<msg><appmsg><title><![CDATA[签到链接]]></title></appmsg></msg>"
    text = fetcher._format_message_text(
        message_content=xml,
        source_content="",
        local_type=49,
        is_group=False,
        db_path=decrypted_dir / "message" / "message_0.db",
        sender_id=0,
    )
    assert text == "[link/file] 签到链接"


def test_local_db_fetcher_extracts_mini_program_title(tmp_path: Path) -> None:
    repo_dir = tmp_path / "wechat-db-decrypt-macos"
    repo_dir.mkdir(parents=True, exist_ok=True)
    decrypted_dir, _target_username = _prepare_minimal_decrypted_tree(repo_dir)

    fetcher = LocalDBMessageFetcher(
        paths=LocalDBPaths(
            repo_dir=repo_dir,
            decrypted_dir=decrypted_dir,
            keys_file=repo_dir / "wechat_keys.json",
            decrypt_script=repo_dir / "decrypt_db.py",
        ),
        auto_decrypt=False,
    )

    xml = (
        "wxid_sender:\\n"
        "<?xml version=\"1.0\"?><msg><appmsg>"
        "<title>新中特第三次签到</title>"
        "<sourcedisplayname>群签到助手</sourcedisplayname>"
        "</appmsg></msg>"
    )
    text = fetcher._format_message_text(
        message_content=xml,
        source_content="",
        local_type=141733920817,
        is_group=True,
        db_path=decrypted_dir / "message" / "message_0.db",
        sender_id=2,
    )
    assert "群签到助手: 新中特第三次签到" in text


def test_local_db_fetcher_normalizes_revoke_xml(tmp_path: Path) -> None:
    repo_dir = tmp_path / "wechat-db-decrypt-macos"
    repo_dir.mkdir(parents=True, exist_ok=True)
    decrypted_dir, _target_username = _prepare_minimal_decrypted_tree(repo_dir)

    fetcher = LocalDBMessageFetcher(
        paths=LocalDBPaths(
            repo_dir=repo_dir,
            decrypted_dir=decrypted_dir,
            keys_file=repo_dir / "wechat_keys.json",
            decrypt_script=repo_dir / "decrypt_db.py",
        ),
        auto_decrypt=False,
    )

    revoke_xml = (
        "<?xml version=\"1.0\"?><sysmsg type=\"revokemsg\"><revokemsg>"
        "<content><![CDATA[\"A\" 撤回了一条消息]]></content>"
        "</revokemsg></sysmsg>"
    )
    text = fetcher._format_message_text(
        message_content=revoke_xml,
        source_content="",
        local_type=10000,
        is_group=False,
        db_path=decrypted_dir / "message" / "message_0.db",
        sender_id=0,
    )
    assert text == "\"A\" 撤回了一条消息"
