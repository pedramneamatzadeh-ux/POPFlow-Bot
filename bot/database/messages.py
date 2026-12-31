"""پیام‌های خود ربات در چنل تست + صندوق پیام‌های غیرپستی (inbox)."""

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class MessagesMixin:
    # ------------------------------------------------------------------
    #  پیام‌های خود ربات (نقطه، پنل و ...) — برای نادیده‌گرفتن در هندلر چنل
    # ------------------------------------------------------------------
    def remember_bot_message(
        self, chat_id: int, message_id: int, kind: str = ""
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO bot_messages (chat_id, message_id, kind)
                VALUES (?, ?, ?)
                ON CONFLICT(chat_id, message_id) DO UPDATE SET
                    kind = excluded.kind
                """,
                (int(chat_id), int(message_id), kind or ""),
            )

    def is_bot_message(self, chat_id: int, message_id: int) -> bool:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM bot_messages WHERE chat_id = ? AND message_id = ?",
                (int(chat_id), int(message_id)),
            ).fetchone()
        return row is not None

    # ------------------------------------------------------------------
    #  صندوق پیام‌های غیرپستی چنل تست (برای دکمهٔ «ثبت به‌عنوان پست»)
    # ------------------------------------------------------------------
    def save_inbox(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        entities_json: str = "[]",
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO inbox (chat_id, message_id, text, entities_json)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(chat_id, message_id) DO UPDATE SET
                    text = excluded.text,
                    entities_json = excluded.entities_json,
                    handled = 0
                """,
                (int(chat_id), int(message_id), text or "", entities_json or "[]"),
            )

    def get_inbox(
        self, chat_id: int, message_id: int
    ) -> Optional[Dict[str, Any]]:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM inbox
                WHERE chat_id = ? AND message_id = ?
                """,
                (int(chat_id), int(message_id)),
            ).fetchone()
        return dict(row) if row else None

    def mark_inbox_handled(self, chat_id: int, message_id: int) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                UPDATE inbox SET handled = 1
                WHERE chat_id = ? AND message_id = ?
                """,
                (int(chat_id), int(message_id)),
            )

    def count_inbox_unhandled(self) -> int:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS total FROM inbox WHERE handled = 0"
            ).fetchone()
        return int(row["total"]) if row else 0