"""هستهٔ دیتابیس: اتصال، اسکیما و migrationها (SQLite)."""

import logging
import sqlite3
from contextlib import contextmanager


logger = logging.getLogger(__name__)


class CoreMixin:
    def __init__(self, path: str) -> None:
        self.path = path

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        # اگر نوشتن دیگری قفل را نگه داشت، تا ۵ ثانیه صبر کن
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA synchronous = NORMAL")

        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    # ------------------------------------------------------------------
    #  اسکیما
    # ------------------------------------------------------------------
    def init(self) -> None:
        with self.connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS admins (
                    user_id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL DEFAULT '',
                    username TEXT NOT NULL DEFAULT '',
                    added_by INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS channels (
                    role TEXT PRIMARY KEY,
                    chat_id INTEGER NOT NULL DEFAULT 0,
                    title TEXT NOT NULL DEFAULT '',
                    username TEXT NOT NULL DEFAULT '',
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL DEFAULT '',
                    test_chat_id INTEGER NOT NULL DEFAULT 0,
                    test_msg_id INTEGER NOT NULL DEFAULT 0,
                    dot_msg_id INTEGER NOT NULL DEFAULT 0,
                    anime_name TEXT NOT NULL DEFAULT '',
                    season TEXT NOT NULL DEFAULT '',
                    part TEXT NOT NULL DEFAULT '',
                    episodes TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    score TEXT NOT NULL DEFAULT '',
                    genres TEXT NOT NULL DEFAULT '',
                    age_rating TEXT NOT NULL DEFAULT '',
                    release_year TEXT NOT NULL DEFAULT '',
                    release_season TEXT NOT NULL DEFAULT '',
                    studio TEXT NOT NULL DEFAULT '',
                    text TEXT NOT NULL DEFAULT '',
                    entities_json TEXT NOT NULL DEFAULT '[]',
                    has_photo INTEGER NOT NULL DEFAULT 0,
                    photo_file_id TEXT NOT NULL DEFAULT '',
                    media_type TEXT NOT NULL DEFAULT 'copy',
                    photo_url TEXT NOT NULL DEFAULT '',
                    buttons_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'new',
                    tentative_at TEXT,
                    slot_date TEXT NOT NULL DEFAULT '',
                    slot_time TEXT NOT NULL DEFAULT '',
                    confirmed_at TEXT,
                    published_at TEXT,
                    published_chat_id INTEGER,
                    published_msg_id INTEGER,
                    meta_status TEXT NOT NULL DEFAULT '',
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    created_by INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE INDEX IF NOT EXISTS idx_posts_status ON posts(status);
                CREATE INDEX IF NOT EXISTS idx_posts_slot
                    ON posts(slot_date, slot_time);
                CREATE INDEX IF NOT EXISTS idx_posts_test_msg
                    ON posts(test_chat_id, test_msg_id);

                CREATE TABLE IF NOT EXISTS anime_meta (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    anime_name TEXT NOT NULL,
                    season TEXT NOT NULL DEFAULT '',
                    part TEXT NOT NULL DEFAULT '',
                    score TEXT NOT NULL DEFAULT '',
                    genres TEXT NOT NULL DEFAULT '',
                    age_rating TEXT NOT NULL DEFAULT '',
                    release_year TEXT NOT NULL DEFAULT '',
                    release_season TEXT NOT NULL DEFAULT '',
                    studio TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    post_id INTEGER,
                    approved_by INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(anime_name, season, part)
                );

                CREATE TABLE IF NOT EXISTS bot_messages (
                    chat_id INTEGER NOT NULL,
                    message_id INTEGER NOT NULL,
                    kind TEXT NOT NULL DEFAULT '',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (chat_id, message_id)
                );

                CREATE TABLE IF NOT EXISTS inbox (
                    chat_id INTEGER NOT NULL,
                    message_id INTEGER NOT NULL,
                    text TEXT NOT NULL DEFAULT '',
                    entities_json TEXT NOT NULL DEFAULT '[]',
                    handled INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (chat_id, message_id)
                );

                CREATE TABLE IF NOT EXISTS api_tokens (
                    id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL UNIQUE,
                    label TEXT NOT NULL DEFAULT '',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    revoked_at TIMESTAMP
                );
                """
            )

        self._migrate()
        self._backfill_button_uids()
        self._drop_obsolete_settings()
        self._import_env_settings()
        self._load_settings()

    # ------------------------------------------------------------------
    #  migrationهای افزایشی (برای نسخه‌های بعدی)
    # ------------------------------------------------------------------
    def _migrate(self) -> None:
        with self.connect() as connection:
            post_columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(posts)"
                ).fetchall()
            }
            expected = {
                "code": "TEXT NOT NULL DEFAULT ''",
                "slot_date": "TEXT NOT NULL DEFAULT ''",
                "slot_time": "TEXT NOT NULL DEFAULT ''",
                "meta_status": "TEXT NOT NULL DEFAULT ''",
                "meta_json": "TEXT NOT NULL DEFAULT '{}'",
                "media_type": "TEXT NOT NULL DEFAULT 'copy'",
                "photo_url": "TEXT NOT NULL DEFAULT ''",
                "has_photo": "INTEGER NOT NULL DEFAULT 0",
                "photo_file_id": "TEXT NOT NULL DEFAULT ''",
                "entities_json": "TEXT NOT NULL DEFAULT '[]'",
                "buttons_json": "TEXT NOT NULL DEFAULT '[]'",
            }
            for column, definition in expected.items():
                if column not in post_columns:
                    connection.execute(
                        f"ALTER TABLE posts ADD COLUMN {column} {definition}"
                    )
                    logger.info("ستون %s به جدول posts اضافه شد.", column)

            meta_columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(anime_meta)"
                ).fetchall()
            }
            meta_expected = {
                "season": "TEXT NOT NULL DEFAULT ''",
                "part": "TEXT NOT NULL DEFAULT ''",
                "release_season": "TEXT NOT NULL DEFAULT ''",
                "studio": "TEXT NOT NULL DEFAULT ''",
            }
            for column, definition in meta_expected.items():
                if column not in meta_columns:
                    connection.execute(
                        f"ALTER TABLE anime_meta ADD COLUMN {column} {definition}"
                    )
                    logger.info("ستون %s به جدول anime_meta اضافه شد.", column)