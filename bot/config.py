"""پیکربندی ربات POPFlow — خواندن .env و نگهداری مقادیر زمان اجرا.

الگو از ربات آپلودر گرفته شده است:
- مقادیر اولیه از `.env` خوانده می‌شوند.
- بعد از اولین اجرا، مقادیر قابل‌تغییر به جدول `settings` دیتابیس منتقل
  می‌شوند و از آن پس پنل «⚙️ تنظیمات» مرجع است (تغییر .env روی
  مقادیر مهاجرت‌کرده اثری ندارد).
"""

import logging
import os
from typing import Any, Dict, List, Optional, Union

from dotenv import load_dotenv


# ریشه پروژه (پوشه‌ای که main.py در آن است) — مستقل از CWD اجرا
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

load_dotenv(os.path.join(_PROJECT_ROOT, ".env"))

logger = logging.getLogger(__name__)

DEFAULT_SLOTS: List[str] = ["08:00", "11:00", "14:00", "17:00", "20:00", "23:00"]


class Config:
    DB_PATH: str = os.path.join(_PROJECT_ROOT, "popflow.db")
    PAGE_SIZE: int = 5
    USERS_PAGE_SIZE: int = 10

    # فاصلهٔ بررسی زمان‌بندی‌ها در حلقهٔ پس‌زمینه (ثانیه)
    SCHEDULER_INTERVAL_SECONDS: int = 15

    def __init__(self) -> None:
        self.BOT_TOKEN: str = os.getenv("BOT_TOKEN", "")

        self.OWNER_ID: Optional[int] = self._parse_optional_id(
            os.getenv("OWNER_ID")
        )

        self.ADMIN_IDS: List[int] = self._parse_id_list(
            os.getenv("ADMIN_IDS", "")
        )

        # کانال‌ها: مقدار env می‌تواند آیدی عددی یا @username باشد.
        # مقدار نهاییِ عددی از دیتابیس (پنل تنظیمات) می‌آید.
        self.TEST_CHANNEL: Optional[Union[int, str]] = self._parse_channel(
            os.getenv("TEST_CHANNEL_ID")
        )
        self.MAIN_CHANNEL: Optional[Union[int, str]] = self._parse_channel(
            os.getenv("MAIN_CHANNEL_ID")
        )
        self.PHOTO_CHANNEL: Optional[Union[int, str]] = self._parse_channel(
            os.getenv("PHOTO_CHANNEL_ID")
        )

        self.DEFAULT_SLOTS: List[str] = self._parse_slots(
            os.getenv("DEFAULT_SLOTS")
        )

        self.AUTO_ASSIGN_SLOT: bool = self._parse_bool(
            os.getenv("AUTO_ASSIGN_SLOT"), True
        )
        self.AUTO_FORMAT: bool = self._parse_bool(
            os.getenv("AUTO_FORMAT"), True
        )
        self.AUTO_METADATA: bool = self._parse_bool(
            os.getenv("AUTO_METADATA"), True
        )

    # ------------------------------------------------------------------
    #  پارسرها
    # ------------------------------------------------------------------
    @staticmethod
    def _parse_optional_id(raw: Optional[str]) -> Optional[int]:
        value = (raw or "").strip()
        if value.isdigit():
            return int(value)
        return None

    @staticmethod
    def _parse_id_list(raw: str) -> List[int]:
        result: List[int] = []
        for part in (raw or "").split(","):
            part = part.strip()
            if part.isdigit() and int(part) > 0:
                value = int(part)
                if value not in result:
                    result.append(value)
        return result

    @staticmethod
    def _parse_channel(
        raw: Optional[str],
    ) -> Optional[Union[int, str]]:
        value = (raw or "").strip()
        if not value:
            return None
        if value.lstrip("-").isdigit():
            return int(value)
        if not value.startswith("@"):
            value = "@" + value
        return value if len(value) > 1 else None

    @staticmethod
    def _parse_slots(raw: Optional[str]) -> List[str]:
        if raw is None or not raw.strip():
            return list(DEFAULT_SLOTS)

        result: List[str] = []
        for part in raw.split(","):
            slot = part.strip()
            if not slot:
                continue
            normalized = _normalize_slot(slot)
            if normalized and normalized not in result:
                result.append(normalized)

        return result or list(DEFAULT_SLOTS)

    @staticmethod
    def _parse_bool(raw: Optional[str], default: bool) -> bool:
        if raw is None or not raw.strip():
            return default
        return raw.strip().lower() in ("1", "true", "yes", "on", "فعال", "روشن")

    # ------------------------------------------------------------------
    #  اعتبارسنجی
    # ------------------------------------------------------------------
    def validate(self) -> None:
        if (
            not self.BOT_TOKEN
            or self.BOT_TOKEN == "YOUR_BOT_TOKEN_HERE"
        ):
            raise ValueError(
                "لطفاً BOT_TOKEN را در فایل .env تنظیم کنید."
            )

        if self.OWNER_ID is None:
            raise ValueError(
                "لطفاً OWNER_ID (آیدی عددی تلگرام مالک) را در فایل .env تنظیم کنید."
            )

    def is_owner(self, user_id: Optional[int]) -> bool:
        return bool(user_id) and user_id == self.OWNER_ID

    def is_admin(self, user_id: Optional[int]) -> bool:
        if not user_id:
            return False
        return user_id == self.OWNER_ID or user_id in self.ADMIN_IDS

    # ------------------------------------------------------------------
    #  تنظیمات API
    # ------------------------------------------------------------------
    @property
    def api_database_path(self) -> str:
        return (os.getenv("POPFLOW_API_DB") or "").strip() or self.DB_PATH

    @property
    def api_host(self) -> str:
        return (os.getenv("POPFLOW_API_HOST") or "").strip() or "127.0.0.1"

    @property
    def api_port(self) -> int:
        raw = (os.getenv("POPFLOW_API_PORT") or "").strip()
        try:
            return int(raw) if raw else 8099
        except ValueError:
            return 8099

    @property
    def api_local_url(self) -> str:
        return f"http://{self.api_host}:{self.api_port}"


def _normalize_slot(raw: str) -> str:
    """«8» / «8:5» / «08:00» را به «08:00» تبدیل می‌کند؛ نامعتبر ⇒ ''."""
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


config = Config()