"""پکیج دیتابیس — کلاس Database از ترکیب mixinها ساخته می‌شود."""

from ..config import config

from .core import CoreMixin
from .settings import SettingsMixin
from .channels import ChannelsMixin, AdminsMixin
from .posts import PostsMixin
from .meta import MetaMixin
from .messages import MessagesMixin


class Database(
    CoreMixin,
    SettingsMixin,
    ChannelsMixin,
    AdminsMixin,
    PostsMixin,
    MetaMixin,
    MessagesMixin,
):
    pass


db = Database(config.DB_PATH)

__all__ = ["Database", "db"]