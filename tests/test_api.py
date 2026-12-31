"""تست API فقط‌خواندنی (لایهٔ داده + سرور HTTP)."""

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bot.api import server as api_server  # noqa: E402
from bot.api import store as api_store  # noqa: E402
from bot.config import config  # noqa: E402
from bot.database import Database  # noqa: E402
from bot.services import api_tokens  # noqa: E402


class ApiDataTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_owner = config.OWNER_ID
        config.OWNER_ID = 5240053330
        self.db_path = os.path.join(self._tmp.name, "popflow.db")
        self.db = Database(self.db_path)
        self.db.init()

        self.db.upsert_meta(
            "Psycho-Pass", "2", "",
            data={"score": "8.6", "genres": "اکشن", "studio": "Production I.G"},
            post_id=1, approved_by=5240053330,
        )
        post_id = self.db.create_post(
            test_chat_id=-100123, test_msg_id=1, text="متن",
            anime_name="Psycho-Pass", created_by=5240053330,
        )
        self.db.set_tentative(post_id, "2026-12-28 08:00:00", "2026-12-28", "11:00", "#P20261228_1100")
        self.db.confirm_post(post_id, "2026-12-27 10:00:00")
        self.token, _ = api_tokens.create_token(self.db, label="test")

        self.storage = api_store.Storage(self.db_path)

    def tearDown(self) -> None:
        config.OWNER_ID = self._orig_owner
        self._tmp.cleanup()

    def test_meta_lookup(self):
        meta = self.storage.meta_by_key("Psycho-Pass", "2", "")
        self.assertIsNotNone(meta)
        self.assertEqual(meta["score"], "8.6")
        self.assertIsNone(self.storage.meta_by_key("Unknown", "1", ""))

    def test_meta_list_and_count(self):
        items = self.storage.meta_list("psycho", limit=10, offset=0)
        self.assertEqual(len(items), 1)
        self.assertEqual(self.storage.meta_count("psycho"), 1)
        self.assertEqual(self.storage.meta_count(), 1)

    def test_post_by_code(self):
        post = self.storage.post_by_code("#P20261228_1100")
        self.assertIsNotNone(post)
        self.assertEqual(post["status"], "confirmed")
        self.assertNotIn("text", post)  # متن پست در API نیست
        self.assertIsNone(self.storage.post_by_code("#P00000000_00"))

    def test_token_verification(self):
        auth = self.storage.verify_token(self.token)
        self.assertIsNotNone(auth)
        self.assertIsNone(self.storage.verify_token("wrong-token"))
        self.assertIsNone(self.storage.verify_token(None))

    def test_revoked_token_rejected(self):
        api_tokens.revoke_token(self.db, "no-such-id")
        token_id = self.storage.verify_token(self.token)["id"]
        api_tokens.revoke_token(self.db, token_id)
        self.assertIsNone(self.storage.verify_token(self.token))


class ApiHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_owner = config.OWNER_ID
        config.OWNER_ID = 5240053330
        self.db_path = os.path.join(self._tmp.name, "popflow.db")
        self.db = Database(self.db_path)
        self.db.init()
        self.db.upsert_meta(
            "Frieren", "1", "", data={"score": "9.1", "genres": "فانتزی"}
        )
        self.token, _ = api_tokens.create_token(self.db, label="test")

        self.httpd = api_server.build_server(
            host="127.0.0.1", port=0, storage=api_store.Storage(self.db_path)
        )
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        config.OWNER_ID = self._orig_owner
        self._tmp.cleanup()

    def _get(self, path: str, token=None, method: str = "GET"):
        url = f"http://127.0.0.1:{self.port}{path}"
        request = urllib.request.Request(url, method=method)
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_health(self):
        status, body = self._get("/healthz")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])

    def test_unauthorized(self):
        status, body = self._get("/v1/meta?anime=Frieren")
        self.assertEqual(status, 401)
        self.assertEqual(body["error"]["code"], "unauthorized")

    def test_meta_lookup_http(self):
        status, body = self._get("/v1/meta?anime=Frieren&season=1", self.token)
        self.assertEqual(status, 200)
        self.assertTrue(body["found"])
        self.assertEqual(body["meta"]["score"], "9.1")

    def test_meta_not_found(self):
        status, body = self._get("/v1/meta?anime=Unknown", self.token)
        self.assertEqual(status, 404)

    def test_method_not_allowed(self):
        status, _ = self._get("/v1/meta?anime=Frieren", self.token, method="POST")
        self.assertEqual(status, 405)


if __name__ == "__main__":
    unittest.main()