"""تنظیمات کلید-مقدار (جدول settings) + import از env — الگوی ربات آپلودر."""

import json
import logging
from typing import Any, Dict, List

from ..config import config

logger = logging.getLogger(__name__)


class SettingsMixin:
    # ------------------------------------------------------------------
    #  خواندن/نوشتن
    # ------------------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT value FROM settings WHERE key = ?",
                (key,),
            ).fetchone()

        if row is None:
            return default

        try:
            return json.loads(row["value"])
        except (TypeError, ValueError):
            logger.warning("مقدار نامعتبر در settings: %s", key)
            return default

    def set_setting(self, key: str, value: Any) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO settings (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (key, json.dumps(value, ensure_ascii=False)),
            )

        self._apply_settings_to_config({key: value})

    # ------------------------------------------------------------------
    #  مهاجرت env → دیتابیس (فقط بار اول؛ بعدش پنل تنظیمات مرجع است)
    # ------------------------------------------------------------------
    def _import_env_settings(self) -> None:
        env_values: Dict[str, Any] = {
            "admin_ids": config.ADMIN_IDS or None,
            "default_slots": config.DEFAULT_SLOTS or None,
            "auto_format": config.AUTO_FORMAT,
            "auto_metadata": config.AUTO_METADATA,
        }

        with self.connect() as connection:
            for key, value in env_values.items():
                if value is None or value == []:
                    continue

                exists = connection.execute(
                    "SELECT 1 FROM settings WHERE key = ?",
                    (key,),
                ).fetchone()
                if exists:
                    continue

                connection.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?)",
                    (key, json.dumps(value, ensure_ascii=False)),
                )
                logger.info("تنظیم «%s» از env به دیتابیس منتقل شد.", key)

            # کانال‌ها: جدول channels مرجع است؛ env فقط بار اول مقدار می‌دهد
            for role, value in (
                ("test", config.TEST_CHANNEL),
                ("main", config.MAIN_CHANNEL),
                ("photo", config.PHOTO_CHANNEL),
            ):
                if value is None:
                    continue
                exists = connection.execute(
                    "SELECT 1 FROM channels WHERE role = ?",
                    (role,),
                ).fetchone()
                if exists:
                    continue
                if isinstance(value, int):
                    connection.execute(
                        "INSERT INTO channels (role, chat_id, title, username)"
                        " VALUES (?, ?, '', '')",
                        (role, value),
                    )
                else:
                    connection.execute(
                        "INSERT INTO channels (role, chat_id, title, username)"
                        " VALUES (?, 0, '', ?)",
                        (role, str(value)),
                    )
                logger.info("کانال «%s» از env به دیتابیس منتقل شد.", role)

    OBSOLETE_KEYS = ("auto_assign_slot",)

    def _drop_obsolete_settings(self) -> None:
        """کلیدهایی که دیگر وجود ندارند (مثل «انتساب خودکار اسلات») را پاک کن."""
        with self.connect() as connection:
            for key in self.OBSOLETE_KEYS:
                cursor = connection.execute(
                    "DELETE FROM settings WHERE key = ?", (key,)
                )
                if cursor.rowcount:
                    logger.info("تنظیم منسوخ «%s» از دیتابیس حذف شد.", key)

    def _load_settings(self) -> None:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT key, value FROM settings"
            ).fetchall()

        if not rows:
            return

        data: Dict[str, Any] = {}
        for row in rows:
            try:
                data[row["key"]] = json.loads(row["value"])
            except (TypeError, ValueError):
                logger.warning("مقدار JSON نامعتبر در settings: %s", row["key"])

        self._apply_settings_to_config(data)

        # کانال‌ها از جدول channels روی config اعمال می‌شوند
        for role, attribute in (
            ("test", "TEST_CHANNEL"),
            ("main", "MAIN_CHANNEL"),
            ("photo", "PHOTO_CHANNEL"),
        ):
            channel = self.get_channel(role)
            if channel:
                setattr(config, attribute, self._channel_value(channel))
            else:
                setattr(config, attribute, None)

    def _apply_settings_to_config(self, data: Dict[str, Any]) -> None:
        admin_ids = data.get("admin_ids")
        if isinstance(admin_ids, list):
            valid: List[int] = []
            for item in admin_ids:
                try:
                    value = int(str(item).strip())
                except (TypeError, ValueError):
                    continue
                if value > 0 and value not in valid:
                    valid.append(value)
            config.ADMIN_IDS = valid

        slots = data.get("default_slots")
        if isinstance(slots, list):
            cleaned: List[str] = []
            for item in slots:
                normalized = _normalize_slot(str(item))
                if normalized and normalized not in cleaned:
                    cleaned.append(normalized)
            if cleaned:
                config.DEFAULT_SLOTS = cleaned

        for key, attribute in (
            ("auto_format", "AUTO_FORMAT"),
            ("auto_metadata", "AUTO_METADATA"),
        ):
            if key in data:
                value = data.get(key)
                if isinstance(value, bool):
                    setattr(config, attribute, value)
                elif isinstance(value, (int, float)):
                    setattr(config, attribute, bool(value))
                elif isinstance(value, str):
                    setattr(
                        config,
                        attribute,
                        value.strip().lower() in ("1", "true", "yes", "on"),
                    )

    # ------------------------------------------------------------------
    #  کمکی‌ها
    # ------------------------------------------------------------------
    def list_settings(self) -> Dict[str, Any]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT key, value FROM settings"
            ).fetchall()

        result: Dict[str, Any] = {}
        for row in rows:
            try:
                result[row["key"]] = json.loads(row["value"])
            except (TypeError, ValueError):
                result[row["key"]] = row["value"]
        return result


def _normalize_slot(raw: str) -> str:
    text = (raw or "").strip().replace(".", ":")
    if not text:
        return ""
    if ":" in text:
        hour_raw, minute_raw = text.split(":", 1)
    else:
        hour_raw, minute_raw = text, "0"
    if not hour_raw.isdigit():
        return ""
    hour = int(hour_raw)
    minute = int(minute_raw) if minute_raw.isdigit() else 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return ""
    return f"{hour:02d}:{minute:02d}"