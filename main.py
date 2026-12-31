"""نقطهٔ شروع اجرای ربات POPFlow."""

import logging

from bot.application import build_application
from bot.config import config
from bot.constants import BOT_VERSION, BOT_VERSION_DATE
from bot.database import db

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

# لاگ‌های httpx/httpcore در سطح INFO کل URL (شامل توکن ربات) را چاپ می‌کنند؛
# برای جلوگیری از افشای توکن در لاگ، WARNING می‌شوند.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


def preflight() -> bool:
    """چک‌های پیش‌از‌راه‌اندازی. False یعنی ربات نباید بالا بیاید."""
    try:
        config.validate()
    except ValueError as err:
        logger.error("⚠️ خطای پیکربندی: %s", err)
        return False

    db.init()

    if not config.OWNER_ID:
        logger.error("⚠️ OWNER_ID تنظیم نشده است.")
        return False

    if not db.channel_target("test"):
        logger.warning(
            "⚠️ چنل تست تنظیم نشده است — از «⚙️ تنظیمات» آن را ثبت کنید."
        )
    if not db.channel_target("main"):
        logger.warning(
            "⚠️ چنل اصلی تنظیم نشده است — از «⚙️ تنظیمات» آن را ثبت کنید."
        )

    return True


def main() -> None:
    if not preflight():
        return

    logger.info("مالک ربات: %s", config.OWNER_ID)
    logger.info("ادمین‌ها: %s", ", ".join(map(str, config.ADMIN_IDS)) or "—")
    logger.info("چنل تست: %s", db.channel_target("test"))
    logger.info("چنل اصلی: %s", db.channel_target("main"))
    logger.info("اسلات‌های پیش‌فرض: %s", ", ".join(config.DEFAULT_SLOTS))

    try:
        application = build_application()
    except Exception as exc:  # noqa: BLE001 — پیام واضح به جای traceback خام
        logger.exception("ساخت ربات ناموفق بود: %s", exc)
        logger.error(
            "ربات بالا نیامد. اگر خطای AttributeError دربارهٔ filters/UpdateType است، "
            "نسخهٔ python-telegram-bot را چک کنید: pip install -r requirements.txt"
        )
        return

    logger.info(
        "ربات POPFlow نسخهٔ %s (%s) در حال اجراست...",
        BOT_VERSION,
        BOT_VERSION_DATE,
    )
    application.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()