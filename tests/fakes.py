"""ابزارهای ساختگی (fake) برای تست هندلرها بدون اتصال واقعی به تلگرام."""

from types import SimpleNamespace


class FakeUser:
    def __init__(self, user_id: int = 1, first_name: str = "Admin", username: str = "admin"):
        self.id = user_id
        self.first_name = first_name
        self.last_name = ""
        self.username = username
        self.full_name = first_name


class FakeChat:
    def __init__(self, chat_id: int, chat_type: str = "private", title: str = "", username: str = ""):
        self.id = chat_id
        self.type = chat_type
        self.title = title
        self.username = username


class FakeMessage:
    def __init__(
        self,
        message_id: int,
        chat: FakeChat,
        text: str = "",
        entities=None,
        caption: str = "",
        caption_entities=None,
        photo=None,
        from_user=None,
    ):
        self.message_id = message_id
        self.chat = chat
        self.text = text or None
        self.entities = entities or []
        self.caption = caption or None
        self.caption_entities = caption_entities or []
        self.photo = photo or []
        self.from_user = from_user
        self.replies = []
        self.deleted = False

    async def reply_text(self, text=None, reply_markup=None, **kwargs):
        self.replies.append((text, reply_markup))
        return FakeSent(self.message_id)

    async def delete(self):
        self.deleted = True
        return True


class FakeSent:
    def __init__(self, message_id: int):
        self.message_id = message_id


class FakeBot:
    """بات ساختگی: همهٔ تماس‌ها را در self.calls ثبت می‌کند."""

    def __init__(self, bot_id: int = 999):
        self.id = bot_id
        self.calls = []
        self._next_id = 5000

    def _next(self) -> int:
        self._next_id += 1
        return self._next_id

    async def send_message(self, **kwargs):
        self.calls.append(("send_message", kwargs))
        return FakeSent(self._next())

    async def edit_message_text(self, **kwargs):
        self.calls.append(("edit_message_text", kwargs))
        return FakeSent(kwargs.get("message_id", 0))

    async def send_document(self, **kwargs):
        self.calls.append(("send_document", kwargs))
        return FakeSent(self._next())

    async def send_photo(self, **kwargs):
        self.calls.append(("send_photo", kwargs))
        return FakeSent(self._next())

    async def copy_message(self, **kwargs):
        self.calls.append(("copy_message", kwargs))
        return FakeSent(self._next())

    async def edit_message_reply_markup(self, **kwargs):
        self.calls.append(("edit_message_reply_markup", kwargs))
        return FakeSent(kwargs.get("message_id", 0))

    async def pin_chat_message(self, **kwargs):
        self.calls.append(("pin_chat_message", kwargs))
        return True

    async def delete_message(self, **kwargs):
        self.calls.append(("delete_message", kwargs))
        return True

    async def get_chat(self, chat_id):
        self.calls.append(("get_chat", {"chat_id": chat_id}))
        return FakeChat(
            int(chat_id) if str(chat_id).lstrip("-").isdigit() else 0,
            "channel",
            title="Test Channel",
            username="",
        )

    async def get_chat_member(self, chat_id, user_id):
        self.calls.append(("get_chat_member", {"chat_id": chat_id, "user_id": user_id}))
        return SimpleNamespace(status="administrator")

    def calls_of(self, method: str):
        return [kwargs for name, kwargs in self.calls if name == method]


class FakeQuery:
    def __init__(self, data: str, message: FakeMessage = None, user: FakeUser = None):
        self.data = data
        self.message = message
        self.from_user = user
        self.answers = []
        self.edits = []

    async def answer(self, text=None, show_alert=False):
        self.answers.append((text, show_alert))

    async def edit_message_text(self, text=None, reply_markup=None, parse_mode=None, **kwargs):
        self.edits.append((text, reply_markup, parse_mode))
        return self.message


class FakeContext:
    def __init__(self, bot: FakeBot = None):
        self.bot = bot or FakeBot()
        self.user_data = {}
        self.chat_data = {}
        self.args = []
        self.application = SimpleNamespace(bot_data={})


def make_update(message=None, chat=None, user=None, query=None, edited_channel_post=None):
    return SimpleNamespace(
        effective_message=message,
        effective_chat=chat,
        effective_user=user,
        callback_query=query,
        edited_channel_post=edited_channel_post,
        message=message,
    )


def py_entities(text, entities):
    """entityهای ارسال‌شده به تلگرام (آفست UTF-16) را به ایندکس پایتون برمی‌گرداند.

    برای تست‌ها: متن و entityهای ارسال‌شده را بده، لیست dict با آفست پایتون بگیر.
    """
    from bot.utils import entities_dicts, entities_from_utf16

    return entities_from_utf16(text, entities_dicts(entities or []))
