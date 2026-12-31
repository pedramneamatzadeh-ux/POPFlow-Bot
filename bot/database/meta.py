"""متادیتای انیمه‌ها — جدول anime_meta که در اختیار ربات آپلودر (API) قرار می‌گیرد."""

import json
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

META_FIELDS = (
    "score",
    "genres",
    "age_rating",
    "release_year",
    "release_season",
    "studio",
    "summary",
)


class MetaMixin:
    def upsert_meta(
        self,
        anime_name: str,
        season: str = "",
        part: str = "",
        data: Optional[Dict[str, Any]] = None,
        post_id: Optional[int] = None,
        approved_by: Optional[int] = None,
    ) -> Tuple[int, bool]:
        """ثبت/به‌روزرسانی متادیتا؛ خروجی (شناسه، آیا رکورد تازه ساخته شد)."""
        data = data or {}
        name = (anime_name or "").strip()
        season = (season or "").strip()
        part = (part or "").strip()

        # فقط فیلدهایی که در data هستند به‌روزرسانی می‌شوند (بقیه دست‌نخورده)
        provided = [
            field for field in META_FIELDS if field in data
        ]
        if not provided:
            provided = list(META_FIELDS)

        with self.connect() as connection:
            existing = connection.execute(
                """
                SELECT id FROM anime_meta
                WHERE anime_name = ? AND season = ? AND part = ?
                """,
                (name, season, part),
            ).fetchone()

            values = tuple(
                str(data.get(field, "") or "") for field in META_FIELDS
            )

            if existing:
                assignments = ", ".join(f"{field} = ?" for field in provided)
                update_values = tuple(
                    str(data.get(field, "") or "") for field in provided
                )
                connection.execute(
                    f"""
                    UPDATE anime_meta SET
                        {assignments},
                        post_id = COALESCE(?, post_id),
                        approved_by = COALESCE(?, approved_by),
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    update_values + (post_id, approved_by, int(existing["id"])),
                )
                return int(existing["id"]), False

            cursor = connection.execute(
                f"""
                INSERT INTO anime_meta (
                    anime_name, season, part,
                    {", ".join(META_FIELDS)},
                    post_id, approved_by
                ) VALUES (?, ?, ?, {", ".join("?" for _ in META_FIELDS)}, ?, ?)
                """,
                (name, season, part) + values + (post_id, approved_by),
            )
            return int(cursor.lastrowid), True

    def get_meta(
        self,
        anime_name: str,
        season: str = "",
        part: str = "",
    ) -> Optional[Dict[str, Any]]:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM anime_meta
                WHERE anime_name = ? AND season = ? AND part = ?
                """,
                (
                    (anime_name or "").strip(),
                    (season or "").strip(),
                    (part or "").strip(),
                ),
            ).fetchone()
        return dict(row) if row else None

    def get_meta_by_post(self, post_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM anime_meta WHERE post_id = ? ORDER BY id DESC LIMIT 1",
                (int(post_id),),
            ).fetchone()
        return dict(row) if row else None

    def list_meta(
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

    def count_meta(self, query: str = "") -> int:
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

    def delete_meta(self, meta_id: int) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM anime_meta WHERE id = ?",
                (int(meta_id),),
            )
            return cursor.rowcount > 0