"""اعلان‌ها به مالک و ادمین‌ها (بدون تکرار؛ خطاها نادیده گرفته می‌شوند)."""

import logging
from typing import Any, Iterable, List, Optional

from ..config import config
from ..database import db

logger = logging.getLogger(__name__)


def admin_ids() -> List[int]:
    ids: List[int] = []
    if config.OWNER_ID:
        ids.append(config.OWNER_ID)
    for admin_id in config.ADMIN_IDS:
        if admin_id not in ids:
            ids.append(admin_id)
    return ids


async def notify_admins(
    bot,
    text: str,
    **kwargs: Any,
) -> List[int]:
    sent_to: List[int] = []
    for user_id in admin_ids():
        try:
            await bot.send_message(chat_id=user_id, text=text, **kwargs)
            sent_to.append(user_id)
        except Exception as exc:  # noqa: BLE001 — یک ادمین بلاکشده نباید بقیه را قطع کند
            logger.warning("ارسال اعلان به %s ناموفق بود: %s", user_id, exc)
    return sent_to


async def notify_owner(bot, text: str, **kwargs: Any) -> bool:
    if not config.OWNER_ID:
        return False
    try:
        await bot.send_message(chat_id=config.OWNER_ID, text=text, **kwargs)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("ارسال اعلان به مالک ناموفق بود: %s", exc)
        return False