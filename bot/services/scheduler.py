"""حلقهٔ پس‌زمینهٔ انتشار پست‌های تأییدشده در زمان مقرر.

فقط پست‌هایی که وضعیتشان «confirmed» است منتشر می‌شوند؛ زمان موقت به‌تنهایی
هیچ پستی را منتشر نمی‌کند (درخواست صریح مالک).
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from ..config import config
from ..constants import Msg
from ..database import db
from ..utils import build_message_link, utc_now_iso
from .notify import notify_admins
from .publisher import publish_post

logger = logging.getLogger(__name__)


async def process_due_posts(
    bot,
    now_utc: Optional[datetime] = None,
) -> int:
    """پست‌های سررسیده و تأییدشده را منتشر می‌کند. تعداد ارسال موفق را برمی‌گرداند."""
    now_iso = utc_now_iso(now_utc)
    due_posts = db.list_due_posts(now_iso)
    if not due_posts:
        return 0

    main_chat = db.channel_target("main")
    sent_total = 0

    for post in due_posts:
        post_id = int(post["id"])
        if not db.claim_post_for_publish(post_id):
            continue

        if not main_chat:
            db.mark_failed(post_id)
            await notify_admins(
                bot,
                f"⚠️ چنل اصلی تنظیم نشده است؛ انتشار پست <code>{post.get('code') or '#' + str(post_id)}</code> انجام نشد.",
            )
            continue

        result = await publish_post(bot, post, main_chat)
        code = post.get("code") or f"#{post_id}"

        if result.ok and result.message_id:
            db.mark_published(
                post_id,
                main_chat,
                result.message_id,
                utc_now_iso(now_utc),
            )
            sent_total += 1

            main_channel = db.get_channel("main") or {}
            link = build_message_link(
                main_chat if isinstance(main_chat, int) else None,
                main_channel.get("username") or "",
                result.message_id,
            )
            title = (post.get("anime_name") or "").strip()
            await notify_admins(
                bot,
                Msg.PUBLISH_SUCCESS.format(
                    code=code,
                    link=link or "—",
                )
                + (f"\n🎬 {title}" if title else ""),
            )
            _schedule_panel_refresh(bot)
        else:
            db.mark_failed(post_id)
            await notify_admins(
                bot,
                Msg.PUBLISH_FAILED.format(
                    code=code,
                    error=result.error or "خطای نامشخص",
                ),
            )

    return sent_total


def _schedule_panel_refresh(bot) -> None:
    """به‌روزرسانی پنل چنل تست (debounce شده) را زمان‌بندی می‌کند."""
    try:
        from .channel_panel import schedule_refresh

        schedule_refresh(bot)
    except Exception:  # noqa: BLE001 — خطای پنل نباید انتشار را خراب کند
        logger.debug("زمان‌بندی بروزرسانی پنل ناموفق بود", exc_info=True)


async def scheduler_loop(application: Any) -> None:
    while True:
        try:
            await process_due_posts(application.bot)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            logger.exception("خطا در حلقهٔ زمان‌بندی پست‌ها")
        await asyncio.sleep(config.SCHEDULER_INTERVAL_SECONDS)