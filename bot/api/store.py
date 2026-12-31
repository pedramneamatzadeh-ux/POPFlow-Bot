"""لایهٔ دادهٔ فقط‌خواندنی API (برای ربات آپلودر).

این ماژول فقط می‌خواند (`mode=ro` + `PRAGMA query_only=1`)؛ هیچ نوشتنی
روی دیتابیس انجام نمی‌دهد و هیچ ستون/جدولی به دیتابیس اضافه نمی‌کند.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import sqlite3
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

META_FIELDS = (
    "score", "genres", "age_rating", "release_year", "release_season",
    "studio", "summary",
)

POST_PUBLIC_FIELDS = (
    "id", "code", "anime_name", "season", "part", "episodes", "status",
    "tentative_at", "slot_date", "slot_time", "confirmed_at",
    "published_at", "published_chat_id", "published_msg_id",
)


class Storage:
    def __init__(self, path: str) -> None:
        self.path = path

    @contextmanager
    def connect(self):
        uri = f"file:{self.path}?mode=ro"
        connection = sqlite3.connect(uri, uri=True)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only = ON")
        try:
            yield connection
        finally:
            connection.close()

    # ------------------------------------------------------------------
    #  متادیتا
    # ------------------------------------------------------------------
    def meta_by_key(
        self,
        anime: str,
        season: str = "",
        part: str = "",
    ) -> Optional[Dict[str, Any]]:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM anime_meta
                WHERE anime_name = ? AND season = ? AND part = ?
                """,
                ((anime or "").strip(), (season or "").strip(), (part or "").strip()),
            ).fetchone()
        return dict(row) if row else None

    def meta_list(
        self,
        query: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        query = (query or "").strip()
        with self.connect() as connection:
            if query:
                pattern = f"%{query}%"
                rows = connection.execute(
                    """
                    SELECT * FROM anime_meta
                    WHERE anime_name LIKE ? OR studio LIKE ? OR genres LIKE ?
                    ORDER BY anime_name COLLATE NOCASE ASC
                    LIMIT ? OFFSET ?
                    """,
                    (pattern, pattern, pattern, int(limit), int(offset)),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT * FROM anime_meta
                    ORDER BY anime_name COLLATE NOCASE ASC
                    LIMIT ? OFFSET ?
                    """,
                    (int(limit), int(offset)),
                ).fetchall()
        return [dict(row) for row in rows]

    def meta_count(self, query: str = "") -> int:
        query = (query or "").strip()
        with self.connect() as connection:
            if query:
                pattern = f"%{query}%"
                row = connection.execute(
                    """
                    SELECT COUNT(*) AS total FROM anime_meta
                    WHERE anime_name LIKE ? OR studio LIKE ? OR genres LIKE ?
                    """,
                    (pattern, pattern, pattern),
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT COUNT(*) AS total FROM anime_meta"
                ).fetchone()
        return int(row["total"]) if row else 0

    # ------------------------------------------------------------------
    #  پست‌ها
    # ------------------------------------------------------------------
    def post_by_code(self, code: str) -> Optional[Dict[str, Any]]:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM posts WHERE code = ? ORDER BY id DESC LIMIT 1",
                ((code or "").strip(),),
            ).fetchone()
        if not row:
            return None
        data = dict(row)
        return {key: data.get(key) for key in POST_PUBLIC_FIELDS}

    def post_list(
        self,
        status: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        status = (status or "").strip()
        with self.connect() as connection:
            if status:
                rows = connection.execute(
                    """
                    SELECT * FROM posts WHERE status = ?
                    ORDER BY id DESC LIMIT ? OFFSET ?
                    """,
                    (status, int(limit), int(offset)),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT * FROM posts ORDER BY id DESC LIMIT ? OFFSET ?
                    """,
                    (int(limit), int(offset)),
                ).fetchall()
        return [
            {key: dict(row).get(key) for key in POST_PUBLIC_FIELDS}
            for row in rows
        ]

    def post_count(self, status: str = "") -> int:
        status = (status or "").strip()
        with self.connect() as connection:
            if status:
                row = connection.execute(
                    "SELECT COUNT(*) AS total FROM posts WHERE status = ?",
                    (status,),
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT COUNT(*) AS total FROM posts"
                ).fetchone()
        return int(row["total"]) if row else 0

    # ------------------------------------------------------------------
    #  توکن‌ها (فقط خواندن برای احراز هویت)
    # ------------------------------------------------------------------
    def verify_token(self, raw: Optional[str]) -> Optional[Dict[str, Any]]:
        if not raw:
            return None
        try:
            with self.connect() as connection:
                rows = connection.execute(
                    "SELECT * FROM api_tokens WHERE revoked_at IS NULL"
                ).fetchall()
        except sqlite3.Error:
            return None

        for row in rows:
            try:
                salt_hex, digest_hex = row["token_hash"].split("$", 1)
                salt = bytes.fromhex(salt_hex)
            except (ValueError, AttributeError, KeyError):
                continue
            candidate = hashlib.pbkdf2_hmac(
                "sha256", raw.encode("utf-8"), salt, 120_000
            ).hex()
            if hmac.compare_digest(candidate, digest_hex):
                return dict(row)
        return None