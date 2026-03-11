from __future__ import annotations

import threading
from typing import Optional

from models import MessageRecord


class _SessionData:
    """Per-session state container."""

    __slots__ = ("messages", "image_history", "last_overthrow_index", "gen_lock")

    def __init__(self) -> None:
        self.messages: list[MessageRecord] = []
        self.image_history: list[dict] = []
        self.last_overthrow_index: int = 0
        self.gen_lock = threading.Lock()


class MessageStore:
    """Thread-safe in-memory store keyed by session_id."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, _SessionData] = {}

    def _get_session(self, session_id: str) -> _SessionData:
        if session_id not in self._sessions:
            self._sessions[session_id] = _SessionData()
        return self._sessions[session_id]

    # ── existing methods ───────────────────────────────────────

    def add_message(self, session_id: str, record: MessageRecord) -> None:
        with self._lock:
            self._get_session(session_id).messages.append(record)

    def get_message(self, message_id: str) -> Optional[MessageRecord]:
        with self._lock:
            for sess in self._sessions.values():
                for msg in sess.messages:
                    if msg.message_id == message_id:
                        return msg
        return None

    def get_history(self, session_id: str) -> list[MessageRecord]:
        with self._lock:
            sess = self._sessions.get(session_id)
            return list(sess.messages) if sess else []

    def add_image(self, session_id: str, image_info: dict) -> None:
        with self._lock:
            self._get_session(session_id).image_history.append(image_info)

    def get_image_by_label(self, session_id: str, label: str) -> Optional[str]:
        with self._lock:
            for img in self._get_session(session_id).image_history:
                if img["label"] == label:
                    return img["path"]
        return None

    def next_image_label(self, session_id: str) -> str:
        with self._lock:
            n = len(self._get_session(session_id).image_history) + 1
            return f"\u56fe{n}"

    def get_image_list_for_prompt(self, session_id: str) -> str:
        with self._lock:
            labels = [img["label"] for img in self._get_session(session_id).image_history]
        if not labels:
            return "\u5f53\u524d\u6ca1\u6709\u5df2\u751f\u6210\u7684\u56fe\u7247"
        return "\u5f53\u524d\u5df2\u6709\u56fe\u7247\uff1a" + "\u3001".join(labels)

    def get_gen_lock(self, session_id: str) -> threading.Lock:
        with self._lock:
            return self._get_session(session_id).gen_lock

    def get_image_message_by_label(self, session_id: str, label: str) -> Optional[MessageRecord]:
        """根据图片标签查找生成该图片的 MessageRecord。"""
        with self._lock:
            sess = self._get_session(session_id)
            for img in sess.image_history:
                if img["label"] == label:
                    target_id = img["message_id"]
                    for msg in sess.messages:
                        if msg.message_id == target_id:
                            return msg
        return None

    # ── new methods ────────────────────────────────────────────

    def mark_overthrow(self, session_id: str, message_id: str) -> None:
        with self._lock:
            sess = self._get_session(session_id)
            for i, msg in enumerate(sess.messages):
                if msg.message_id == message_id:
                    sess.last_overthrow_index = i
                    return

    def get_context_messages(self, session_id: str) -> list[str]:
        with self._lock:
            sess = self._get_session(session_id)
            msgs = sess.messages[sess.last_overthrow_index:]

            last_img_idx = -1
            for i in range(len(msgs) - 1, -1, -1):
                if msgs[i].image_path is not None:
                    last_img_idx = i
                    break

            result: list[str] = []
            if last_img_idx >= 0:
                img_msg = msgs[last_img_idx]
                if img_msg.accumulated_summary:
                    result.append(img_msg.accumulated_summary)
                elif img_msg.analysis is not None and img_msg.analysis.summary:
                    result.append(img_msg.analysis.summary)
                for msg in msgs[last_img_idx + 1:]:
                    if (
                        msg.analysis is not None
                        and msg.analysis.referenced_image is None
                        and not msg.analysis.rule_violated
                    ):
                        result.append(msg.content)
            else:
                for msg in msgs:
                    if (
                        msg.analysis is not None
                        and msg.analysis.referenced_image is None
                        and not msg.analysis.rule_violated
                    ):
                        result.append(msg.content)

            return result


store = MessageStore()
