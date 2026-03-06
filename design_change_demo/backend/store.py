from __future__ import annotations

from collections import defaultdict
from typing import Optional

from models import MessageRecord


class MessageStore:
    """Thread-safe in-memory store keyed by session_id."""

    def __init__(self) -> None:
        self._sessions: dict[str, list[MessageRecord]] = defaultdict(list)

    def add_message(self, session_id: str, record: MessageRecord) -> None:
        self._sessions[session_id].append(record)

    def get_message(self, message_id: str) -> Optional[MessageRecord]:
        for messages in self._sessions.values():
            for msg in messages:
                if msg.message_id == message_id:
                    return msg
        return None

    def get_history(self, session_id: str) -> list[MessageRecord]:
        return list(self._sessions.get(session_id, []))


store = MessageStore()
