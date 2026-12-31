"""ابزار خط فرمان مدیریت API فقط‌خواندنی POPFlow.

    python3 -m bot.api.cli token-create --label uploader
    python3 -m bot.api.cli token-list
    python3 -m bot.api.cli token-revoke <token_id>
    python3 -m bot.api.cli serve [--host 127.0.0.1] [--port 8099]

توکن خام فقط یک‌بار پس از `token-create` چاپ می‌شود؛ در دیتابیس فقط هش
PBKDF2 ذخیره می‌شود.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from typing import Optional

from . import server as api_server
from ..database import Database
from ..services import api_tokens

logger = logging.getLogger("bot.api.cli")


def _database(path: Optional[str]) -> Database:
    db_path = (path or os.getenv("POPFLOW_API_DB") or "").strip() or api_server.DEFAULT_DB
    database = Database(db_path)
    database.init()
    return database


def cmd_token_create(args) -> int:
    database = _database(args.db)
    raw, info = api_tokens.create_token(database, label=args.label or "")
    print("🔑 توکن تازه (فقط همین‌بار نمایش داده می‌شود؛ جای امن ذخیره کن):")
    print(raw)
    print(json.dumps(info, ensure_ascii=False))
    return 0


def cmd_token_list(args) -> int:
    database = _database(args.db)
    print(json.dumps(api_tokens.list_tokens(database), ensure_ascii=False, indent=2))
    return 0


def cmd_token_revoke(args) -> int:
    database = _database(args.db)
    ok = api_tokens.revoke_token(database, args.token_id)
    print("✅ توکن لغو شد." if ok else "⚠️ توکن پیدا نشد یا قبلاً لغو شده بود.")
    return 0 if ok else 1


def cmd_serve(args) -> int:
    if args.host:
        os.environ["POPFLOW_API_HOST"] = args.host
    if args.port:
        os.environ["POPFLOW_API_PORT"] = str(args.port)
    if args.db:
        os.environ["POPFLOW_API_DB"] = args.db
    return api_server.main()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m bot.api.cli",
        description="مدیریت API فقط‌خواندنی POPFlow برای ربات آپلودر",
    )
    parser.add_argument("--db", help="مسیر popflow.db (پیش‌فرض: POPFLOW_API_DB)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("token-create", help="ساخت توکن تازه")
    p.add_argument("--label", default="", help="برچسب (مثلاً uploader)")
    p.set_defaults(func=cmd_token_create)

    p = sub.add_parser("token-list", help="فهرست توکن‌ها (بدون مقدار خام)")
    p.set_defaults(func=cmd_token_list)

    p = sub.add_parser("token-revoke", help="لغو توکن")
    p.add_argument("token_id")
    p.set_defaults(func=cmd_token_revoke)

    p = sub.add_parser("serve", help="اجرای سرور API")
    p.add_argument("--host", default=None)
    p.add_argument("--port", type=int, default=None)
    p.set_defaults(func=cmd_serve)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())