"""پست‌ها: ثبت، ویرایش، زمان‌بندی موقت/نهایی، صف انتشار و آمار."""

import logging
from typing import Any, Dict, List, Optional

from ..constants import (
    ACTIVE_STATUSES,
    ALL_STATUSES,
    STATUS_CONFIRMED,
    STATUS_FAILED,
    STATUS_PUBLISHED,
    STATUS_PUBLISHING,
    STATUS_TENTATIVE,
    STATUS_CANCELLED,
    STATUS_NEW,
)

logger = logging.getLogger(__name__)

# ستون‌هایی که update_post اجازهٔ تغییرشان را دارد
UPDATABLE_COLUMNS = {
    "code",
    "anime_name",
    "season",
    "part",
    "episodes",
    "summary",
    "score",
    "genres",
    "age_rating",
    "release_year",
    "release_season",
    "studio",
    "text",
    "entities_json",
    "has_photo",
    "photo_file_id",
    "media_type",
    "photo_url",
    "buttons_json",
    "dot_msg_id",
    "meta_status",
    "meta_json",
    "slot_date",
    "slot_time",
    "tentative_at",
    "confirmed_at",
    "published_at",
    "published_chat_id",
    "published_msg_id",
}

FILTER_MAP = {
    "all": None,
    "unscheduled": (STATUS_NEW,),
    "tentative": (STATUS_TENTATIVE,),
    "confirmed": (STATUS_CONFIRMED,),
    "published": (STATUS_PUBLISHED,),
    "failed": (STATUS_FAILED,),
    "cancelled": (STATUS_CANCELLED,),
    "active": ACTIVE_STATUSES,
}


class PostsMixin:
    # ------------------------------------------------------------------
    #  ایجاد و خواندن
    # ------------------------------------------------------------------
    def create_post(
        self,
        *,
        test_chat_id: int = 0,
        test_msg_id: int = 0,
        text: str = "",
        entities_json: str = "[]",
        has_photo: bool = False,
        photo_file_id: str = "",
        media_type: str = "copy",
        created_by: int = 0,
        **fields: Any,
    ) -> int:
        allowed = {
            "anime_name": "",
            "season": "",
            "part": "",
            "episodes": "",
            "summary": "",
            "score": "",
            "genres": "",
            "age_rating": "",
            "release_year": "",
            "release_season": "",
            "studio": "",
            "code": "",
            "status": STATUS_NEW,
            "meta_status": "",
            "meta_json": "{}",
        }
        values = {key: fields.get(key, default) for key, default in allowed.items()}

        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO posts (
                    code, test_chat_id, test_msg_id, anime_name, season, part,
                    episodes, summary, score, genres, age_rating, release_year,
                    release_season, studio, text, entities_json, has_photo,
                    photo_file_id, media_type, status, meta_status, meta_json,
                    created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                          ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    values["code"],
                    int(test_chat_id or 0),
                    int(test_msg_id or 0),
                    values["anime_name"],
                    values["season"],
                    values["part"],
                    values["episodes"],
                    values["summary"],
                    values["score"],
                    values["genres"],
                    values["age_rating"],
                    values["release_year"],
                    values["release_season"],
                    values["studio"],
                    text or "",
                    entities_json or "[]",
                    1 if has_photo else 0,
                    photo_file_id or "",
                    media_type or "copy",
                    values["status"],
                    values["meta_status"],
                    values["meta_json"],
                    int(created_by or 0),
                ),
            )
            post_id = int(cursor.lastrowid)

        return post_id

    def get_post(self, post_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM posts WHERE id = ?",
                (int(post_id),),
            ).fetchone()
        return dict(row) if row else None

    def get_post_by_test_message(
        self, chat_id: int, message_id: int
    ) -> Optional[Dict[str, Any]]:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM posts
                WHERE test_chat_id = ? AND test_msg_id = ?
                ORDER BY id DESC LIMIT 1
                """,
                (int(chat_id), int(message_id)),
            ).fetchone()
        return dict(row) if row else None

    def update_post(self, post_id: int, **fields: Any) -> bool:
        clean = {
            key: value
            for key, value in fields.items()
            if key in UPDATABLE_COLUMNS
        }
        if not clean:
            return False

        assignments = ", ".join(f"{key} = ?" for key in clean)
        params = list(clean.values()) + [int(post_id)]
        with self.connect() as connection:
            cursor = connection.execute(
                f"UPDATE posts SET {assignments}, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                params,
            )
            return cursor.rowcount > 0

    def post_code_exists(
        self, code: str, exclude_post_id: int = 0
    ) -> bool:
        """آیا این شناسه روی پست فعال دیگری ثبت شده است؟"""
        if not code:
            return False
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT 1 FROM posts
                WHERE code = ? AND id != ?
                  AND status IN ('tentative', 'confirmed', 'publishing',
                                 'published', 'failed')
                LIMIT 1
                """,
                (code, int(exclude_post_id)),
            ).fetchone()
        return row is not None

    def delete_post(self, post_id: int) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM posts WHERE id = ?",
                (int(post_id),),
            )
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    #  زمان‌بندی
    # ------------------------------------------------------------------
    def set_tentative(
        self,
        post_id: int,
        utc_iso: str,
        slot_date: str,
        slot_time: str,
        code: str,
    ) -> None:
        """ثبت «زمان موقت» — پست همچنان منتشر نمی‌شود تا تأیید نهایی شود."""
        with self.connect() as connection:
            connection.execute(
                """
                UPDATE posts
                SET tentative_at = ?, slot_date = ?, slot_time = ?,
                    code = ?,
                    status = CASE
                        WHEN status IN ('new', 'tentative', 'failed',
                                        'confirmed')
                        THEN 'tentative' ELSE status END,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (utc_iso, slot_date, slot_time, code, int(post_id)),
            )

    def clear_tentative(self, post_id: int) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                UPDATE posts
                SET tentative_at = NULL, slot_date = '', slot_time = '',
                    code = '',
                    status = CASE WHEN status = 'tentative' THEN 'new'
                                  ELSE status END,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (int(post_id),),
            )

    def _backfill_button_uids(self) -> int:
        """به دکمه‌های ذخیره‌شدهٔ قدیمی شناسهٔ پایدار (uid) می‌دهد.

        فقط دادهٔ داخل `buttons_json` را کامل می‌کند؛ اسکیمای جدول تغییر نمی‌کند.
        """
        from ..services.buttons import (
            deserialize_buttons,
            ensure_uids,
            serialize_buttons,
        )

        with self.connect() as connection:
            rows = connection.execute("SELECT id, buttons_json FROM posts").fetchall()

        changed = 0
        for row in rows:
            buttons = deserialize_buttons(row["buttons_json"])
            if not buttons or all(item.get("uid") for item in buttons):
                continue
            ensure_uids(buttons)
            with self.connect() as connection:
                connection.execute(
                    "UPDATE posts SET buttons_json = ? WHERE id = ?",
                    (serialize_buttons(buttons), int(row["id"])),
                )
            changed += 1
        if changed:
            logger.info("شناسهٔ دکمه‌ها برای %s پست تکمیل شد.", changed)
        return changed

    def confirm_post(self, post_id: int, confirmed_at: str) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE posts
                SET status = 'confirmed', confirmed_at = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND status IN ('tentative', 'failed', 'new')
                  AND tentative_at IS NOT NULL
                """,
                (confirmed_at, int(post_id)),
            )
            return cursor.rowcount > 0

    def cancel_post(self, post_id: int) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE posts
                SET status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND status NOT IN ('published', 'publishing')
                """,
                (STATUS_CANCELLED, int(post_id)),
            )
            return cursor.rowcount > 0

    def claim_post_for_publish(self, post_id: int) -> bool:
        """تبدیل اتمیک وضعیت به publishing تا دو حلقه هم‌زمان نفرستند."""
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE posts
                SET status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND status = 'confirmed'
                """,
                (STATUS_PUBLISHING, int(post_id)),
            )
            return cursor.rowcount > 0

    def mark_published(
        self,
        post_id: int,
        chat_id: int,
        message_id: int,
        published_at: str,
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                UPDATE posts
                SET status = ?, published_at = ?, published_chat_id = ?,
                    published_msg_id = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (STATUS_PUBLISHED, published_at, int(chat_id),
                 int(message_id), int(post_id)),
            )

    def mark_failed(self, post_id: int) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                UPDATE posts
                SET status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (STATUS_FAILED, int(post_id)),
            )

    def retry_post(self, post_id: int) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE posts
                SET status = 'confirmed', updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND status IN ('failed', 'tentative', 'new')
                  AND tentative_at IS NOT NULL
                """,
                (int(post_id),),
            )
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    #  لیست‌ها و آمار
    # ------------------------------------------------------------------
    def _filter_clause(self, status_filter: str) -> str:
        statuses = FILTER_MAP.get(status_filter)
        if not statuses:
            return ""
        placeholders = ", ".join("?" for _ in statuses)
        return f" AND status IN ({placeholders})"

    def _filter_params(self, status_filter: str) -> List[Any]:
        statuses = FILTER_MAP.get(status_filter)
        return list(statuses) if statuses else []

    def list_posts(
        self,
        status_filter: str = "all",
        page: int = 0,
        page_size: int = 5,
    ) -> List[Dict[str, Any]]:
        clause = self._filter_clause(status_filter)
        params = self._filter_params(status_filter)
        offset = max(0, int(page)) * page_size
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM posts
                WHERE 1 = 1 {clause}
                ORDER BY
                    CASE
                        WHEN status IN ('tentative', 'confirmed')
                             AND slot_date != '' THEN 0
                        ELSE 1
                    END,
                    slot_date ASC, slot_time ASC, id DESC
                LIMIT ? OFFSET ?
                """,
                params + [page_size, offset],
            ).fetchall()
        return [dict(row) for row in rows]

    def count_posts(self, status_filter: str = "all") -> int:
        clause = self._filter_clause(status_filter)
        params = self._filter_params(status_filter)
        with self.connect() as connection:
            row = connection.execute(
                f"SELECT COUNT(*) AS total FROM posts WHERE 1 = 1 {clause}",
                params,
            ).fetchone()
        return int(row["total"]) if row else 0

    def count_by_status(self) -> Dict[str, int]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT status, COUNT(*) AS total FROM posts GROUP BY status"
            ).fetchall()
        result = {status: 0 for status in ALL_STATUSES}
        for row in rows:
            result[row["status"]] = int(row["total"])
        return result

    def list_due_posts(self, now_iso: str) -> List[Dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM posts
                WHERE status = 'confirmed'
                  AND tentative_at IS NOT NULL
                  AND tentative_at <= ?
                ORDER BY tentative_at ASC
                """,
                (now_iso,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_by_date(self, date_key: str) -> List[Dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM posts
                WHERE slot_date = ?
                  AND status IN ('tentative', 'confirmed', 'publishing',
                                 'published', 'failed')
                ORDER BY slot_time ASC, id ASC
                """,
                (date_key,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_date_range(
        self, start_key: str, end_key: str
    ) -> List[Dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM posts
                WHERE slot_date BETWEEN ? AND ?
                  AND status IN ('tentative', 'confirmed', 'publishing',
                                 'published', 'failed')
                ORDER BY slot_date ASC, slot_time ASC, id ASC
                """,
                (start_key, end_key),
            ).fetchall()
        return [dict(row) for row in rows]

    def occupied_slot_times(self, date_key: str) -> List[str]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT slot_time FROM posts
                WHERE slot_date = ? AND status IN ('tentative', 'confirmed')
                """,
                (date_key,),
            ).fetchall()
        return [row["slot_time"] for row in rows]

    def post_at_slot(
        self,
        slot_date: str,
        slot_time: str,
        exclude_post_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """پست فعالی که دقیقاً همین تاریخ/ساعت را گرفته است (اگر باشد).

        فقط پستهای فعال (tentative/confirmed/publishing) حساب میشوند؛
        لغوشده/ناموفق جای ساعت را اشغال نمیکنند.
        """
        sql = """
            SELECT * FROM posts
            WHERE slot_date = ? AND slot_time = ?
              AND status IN ('tentative', 'confirmed', 'publishing')
        """
        params: List[Any] = [slot_date, slot_time]
        if exclude_post_id is not None:
            sql += " AND id != ?"
            params.append(int(exclude_post_id))
        sql += " ORDER BY id LIMIT 1"
        with self.connect() as connection:
            row = connection.execute(sql, params).fetchone()
        return dict(row) if row else None

    def count_unscheduled(self) -> int:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS total FROM posts WHERE status = 'new'"
            ).fetchone()
        return int(row["total"]) if row else 0

    def count_active(self) -> int:
        placeholders = ", ".join("?" for _ in ACTIVE_STATUSES)
        with self.connect() as connection:
            row = connection.execute(
                f"SELECT COUNT(*) AS total FROM posts WHERE status IN ({placeholders})",
                list(ACTIVE_STATUSES),
            ).fetchone()
        return int(row["total"]) if row else 0

    def next_post_id(self) -> int:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM posts"
            ).fetchone()
        return int(row["next_id"])