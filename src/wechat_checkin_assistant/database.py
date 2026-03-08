from __future__ import annotations

import sqlite3
from pathlib import Path

from .models import HitEvent, LocationSample


class StateStore:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS hit_events (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              digest TEXT NOT NULL,
              group_name TEXT NOT NULL,
              rule_id TEXT NOT NULL,
              raw_text TEXT NOT NULL,
              message_id_hint TEXT NOT NULL,
              hit_at_epoch INTEGER NOT NULL,
              hit_at_iso TEXT NOT NULL,
              location_source TEXT,
              location_lat REAL,
              location_lng REAL,
              location_accuracy_m REAL
            );

            CREATE INDEX IF NOT EXISTS idx_hit_events_lookup
              ON hit_events(digest, group_name, hit_at_epoch);

            CREATE TABLE IF NOT EXISTS kv_state (
              key TEXT PRIMARY KEY,
              value TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    def seen_recent_hit(
        self,
        digest: str,
        group_name: str,
        now_epoch: int,
        window_seconds: int,
    ) -> bool:
        lower_bound = now_epoch - window_seconds
        query = (
            "SELECT 1 FROM hit_events "
            "WHERE digest = ? AND group_name = ? AND hit_at_epoch >= ? LIMIT 1"
        )
        row = self._conn.execute(query, (digest, group_name, lower_bound)).fetchone()
        return row is not None

    def record_hit(self, event: HitEvent, location: LocationSample | None) -> None:
        self._conn.execute(
            """
            INSERT INTO hit_events (
              digest, group_name, rule_id, raw_text, message_id_hint,
              hit_at_epoch, hit_at_iso,
              location_source, location_lat, location_lng, location_accuracy_m
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event.digest,
                event.group_name,
                event.rule_id,
                event.raw_text,
                event.message_id_hint,
                int(event.hit_at.timestamp()),
                event.hit_at.isoformat(),
                location.source if location else None,
                location.lat if location else None,
                location.lng if location else None,
                location.accuracy_m if location else None,
            ),
        )
        self._conn.commit()

    def set_last_opened_group(self, group_name: str, opened_at_epoch: int) -> None:
        self._conn.execute(
            "INSERT INTO kv_state(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            ("last_opened_group", group_name),
        )
        self._conn.execute(
            "INSERT INTO kv_state(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            ("last_opened_group_epoch", str(opened_at_epoch)),
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()
