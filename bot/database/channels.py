"""کانال‌های ربات (نقش test/main/photo) + ادمین‌ها."""

import logging
from typing import Any, Dict, List, Optional, Union

from ..config import config

logger = logging.getLogger(__name__)

CHANNEL_ROLES = ("test", "main", "photo")

ROLE_TITLES = {
    "test": "چنل تست",
    "main": "چنل اصلی",
    "photo": "چنل عکس",
}


class ChannelsMixin:
    # ------------------------------------------------------------------
    #  کانال‌ها
    # ------------------------------------------------------------------
    def set_channel(
        self,
        role: str,
        chat_id: int,
        title: str = "",
        username: str = "",
    ) -> None:
        if role not in CHANNEL_ROLES:
            raise ValueError(f"نقش کانال نامعتبر است: {role}")

        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO channels (role, chat_id, title, username)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(role) DO UPDATE SET
                    chat_id = excluded.chat_id,
                    title = excluded.title,
                    username = excluded.username,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    role,
                    int(chat_id),
                    (title or "").strip(),
                    (username or "").strip(),
                ),
            )

        setattr(config, self._attribute(role), int(chat_id))

    def set_channel_username(self, role: str, username: str) -> None:
        """ثبت کانال با @username (وقتی آیدی عددی در دسترس نیست)."""
        if role not in CHANNEL_ROLES:
            raise ValueError(f"نقش کانال نامعتبر است: {role}")

        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO channels (role, chat_id, title, username)
                VALUES (?, 0, '', ?)
                ON CONFLICT(role) DO UPDATE SET
                    chat_id = 0,
                    username = excluded.username,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (role, username),
            )

        setattr(config, self._attribute(role), username)

    def get_channel(self, role: str) -> Optional[Dict[str, Any]]:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT role, chat_id, title, username
                FROM channels WHERE role = ?
                """,
                (role,),
            ).fetchone()
        return dict(row) if row else None

    def list_channels(self) -> List[Dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT role, chat_id, title, username FROM channels"
            ).fetchall()
        return [dict(row) for row in rows]

    def remove_channel(self, role: str) -> None:
        with self.connect() as connection:
            connection.execute(
                "DELETE FROM channels WHERE role = ?",
                (role,),
            )
        setattr(config, self._attribute(role), None)

    @staticmethod
    def _attribute(role: str) -> str:
        return {
            "test": "TEST_CHANNEL",
            "main": "MAIN_CHANNEL",
            "photo": "PHOTO_CHANNEL",
        }[role]

    @staticmethod
    def _channel_value(channel: Dict[str, Any]) -> Optional[Union[int, str]]:
        chat_id = int(channel.get("chat_id") or 0)
        if chat_id:
            return chat_id
        username = (channel.get("username") or "").strip()
        return username or None

    def channel_target(self, role: str) -> Optional[Union[int, str]]:
        channel = self.get_channel(role)
        if not channel:
            return None
        return self._channel_value(channel)

    def channel_chat_id(self, role: str) -> Optional[int]:
        channel = self.get_channel(role)
        if not channel:
            return None
        chat_id = int(channel.get("chat_id") or 0)
        return chat_id or None

    def channel_username(self, role: str) -> str:
        channel = self.get_channel(role)
        if not channel:
            return ""
        return channel.get("username") or ""

    def channel_title(self, role: str) -> str:
        channel = self.get_channel(role)
        if not channel:
            return ""
        return channel.get("title") or ""


class AdminsMixin:
    def add_admin(
        self,
        user_id: int,
        name: str = "",
        username: str = "",
        added_by: Optional[int] = None,
    ) -> bool:
        with self.connect() as connection:
            exists = connection.execute(
                "SELECT 1 FROM admins WHERE user_id = ?",
                (int(user_id),),
            ).fetchone()
            if exists:
                return False

            connection.execute(
                """
                INSERT INTO admins (user_id, name, username, added_by)
                VALUES (?, ?, ?, ?)
                """,
                (
                    int(user_id),
                    (name or "").strip(),
                    (username or "").strip(),
                    added_by,
                ),
            )

        self._reload_admin_ids()
        return True

    def remove_admin(self, user_id: int) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM admins WHERE user_id = ?",
                (int(user_id),),
            )
            removed = cursor.rowcount > 0

        if removed:
            self._reload_admin_ids()
        return removed

    def list_admins(self) -> List[Dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT user_id, name, username, added_by, created_at
                FROM admins ORDER BY created_at ASC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def is_admin(self, user_id: Optional[int]) -> bool:
        if not user_id:
            return False
        return config.is_admin(user_id)

    def _reload_admin_ids(self) -> None:
        ids = [int(row["user_id"]) for row in self.list_admins()]
        config.ADMIN_IDS = ids