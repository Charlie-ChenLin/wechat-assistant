from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import timedelta

from .config import RulesConfig
from .models import HitEvent, MessageSnapshot, utc_now


@dataclass(slots=True)
class RuleMatch:
    event: HitEvent
    matched_by: str


def build_message_digest(message: MessageSnapshot) -> str:
    payload = "|".join(
        [
            message.group_name.strip(),
            message.message_text.strip(),
            message.message_id_hint.strip(),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class RuleEngine:
    def __init__(self, config: RulesConfig):
        self._config = config
        self._keywords = [keyword.casefold() for keyword in config.keywords]
        self._regex_patterns = [re.compile(pattern, re.IGNORECASE) for pattern in config.regex_patterns]
        self._window_seconds = int(config.sign_check_window_minutes) * 60

    def find_hit(self, messages: list[MessageSnapshot]) -> RuleMatch | None:
        if not messages:
            return None

        now = utc_now()
        lower_bound = now - timedelta(seconds=self._window_seconds)
        ordered = sorted(messages, key=lambda msg: msg.seen_at, reverse=True)
        for message in ordered:
            if message.group_name != self._config.target_group:
                continue
            if message.seen_at < lower_bound:
                continue

            text = message.message_text.strip()
            if not text:
                continue

            keyword_match = self._match_keyword(text)
            if keyword_match:
                return self._to_match(message, f"keyword:{keyword_match}")

            regex_match = self._match_regex(text)
            if regex_match:
                return self._to_match(message, f"regex:{regex_match}")

        return None

    def _match_keyword(self, text: str) -> str | None:
        folded = text.casefold()
        for keyword in self._keywords:
            if keyword in folded:
                return keyword
        return None

    def _match_regex(self, text: str) -> str | None:
        for pattern in self._regex_patterns:
            if pattern.search(text):
                return pattern.pattern
        return None

    def _to_match(self, message: MessageSnapshot, matched_by: str) -> RuleMatch:
        event = HitEvent(
            rule_id=matched_by,
            group_name=message.group_name,
            digest=build_message_digest(message),
            hit_at=utc_now(),
            raw_text=message.message_text,
            message_id_hint=message.message_id_hint,
        )
        return RuleMatch(event=event, matched_by=matched_by)
