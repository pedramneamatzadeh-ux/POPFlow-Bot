"""سرور HTTP فقط‌خواندنی API برای ربات آپلودر.

* فقط GET (و HEAD) پذیرفته می‌شود؛ بقیهٔ متدها 405.
* احراز هویت: `Authorization: Bearer <token>` (توکن‌ها هش‌شده در دیتابیس).
* پیش‌فرض فقط روی 127.0.0.1 گوش می‌دهد.
* هیچ نوشتنی روی دیتابیس انجام نمی‌شود.

اجرا:
    python3 -m bot.api.cli serve
"""

from __future__ import annotations

import json
import logging
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from . import store

logger = logging.getLogger("bot.api")

DEFAULT_DB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "popflow.db",
)

MAX_LIMIT = 200
DEFAULT_LIMIT = 50


# ---------------------------------------------------------------------------
#  پیکربندی
# ---------------------------------------------------------------------------
def load_settings() -> Dict[str, Any]:
    return {
        "db_path": (os.getenv("POPFLOW_API_DB") or "").strip() or DEFAULT_DB,
        "host": (os.getenv("POPFLOW_API_HOST") or "").strip() or "127.0.0.1",
        "port": _int_env("POPFLOW_API_PORT", 8099),
        "max_limit": _int_env("POPFLOW_API_MAX_LIMIT", MAX_LIMIT),
        "rate_limit_per_minute": _int_env("POPFLOW_API_RATE_LIMIT", 120),
    }


def _int_env(name: str, default: int) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        logger.warning("مقدار نامعتبر برای %s: %r", name, raw)
        return default
    return value if value > 0 else default


# ---------------------------------------------------------------------------
#  پاسخ‌ها
# ---------------------------------------------------------------------------
def error_body(code: str, message: str, **extra: Any) -> Dict[str, Any]:
    body: Dict[str, Any] = {"error": {"code": code, "message": message}}
    body["error"].update(extra)
    return body


def response(
    status: int,
    body: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[int, Dict[str, Any], Dict[str, str]]:
    return status, (body or {}), (headers or {})


class ApiHandler(BaseHTTPRequestHandler):
    server_version = "POPFlowAPI/1"
    sys_version = ""

    storage: store.Storage = None  # type: ignore[assignment]
    settings: Dict[str, Any] = {}
    limiter: "RateLimiter" = None  # type: ignore[assignment]

    # ------------------------------------------------------------------
    #  متدهای HTTP
    # ------------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        self._handle(body=True)

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle(body=False)

    def do_POST(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_PUT(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_PATCH(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_DELETE(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def _method_not_allowed(self) -> None:
        status, body, headers = response(
            405,
            error_body(
                "method_not_allowed",
                "این API فقط‌خواندنی است؛ فقط GET مجاز است.",
            ),
            {"Allow": "GET, HEAD"},
        )
        self._send(status, body, headers)

    # ------------------------------------------------------------------
    #  ابزارها
    # ------------------------------------------------------------------
    def _send(
        self,
        status: int,
        body: Dict[str, Any],
        headers: Optional[Dict[str, str]] = None,
        raw: Optional[bytes] = None,
    ) -> None:
        payload = raw if raw is not None else json.dumps(
            body, ensure_ascii=False, indent=2
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if payload and self.command != "HEAD":
            self.wfile.write(payload)

    def _token(self) -> Optional[str]:
        header = self.headers.get("Authorization", "")
        if header.lower().startswith("bearer "):
            return header[7:].strip()
        return (self.headers.get("X-API-Key") or "").strip() or None

    # ------------------------------------------------------------------
    #  مسیریابی
    # ------------------------------------------------------------------
    def _handle(self, body: bool) -> None:
        started = time.time()
        try:
            status, payload, headers = self._route()
        except Exception:  # noqa: BLE001
            logger.exception("خطای API")
            status, payload, headers = response(
                500, error_body("internal_error", "خطای داخلی سرور.")
            )

        raw = None if body else b""
        self._send(status, payload, headers, raw=raw)
        logger.info(
            "%s %s → %s (%dms)",
            self.command,
            urlparse(self.path).path,
            status,
            int((time.time() - started) * 1000),
        )

    def _route(self) -> Tuple[int, Dict[str, Any], Dict[str, str]]:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        params = parse_qs(parsed.query)

        if path in ("/healthz", "/"):
            return response(
                200,
                {
                    "ok": True,
                    "service": "popflow-api",
                    "version": 1,
                },
            )

        auth = self.storage.verify_token(self._token())
        if not auth:
            return response(
                401,
                error_body(
                    "unauthorized",
                    "توکن معتبر لازم است (Authorization: Bearer …).",
                ),
                {"WWW-Authenticate": 'Bearer realm="popflow"'},
            )

        if not self.limiter.allow(auth["id"]):
            return response(
                429,
                error_body(
                    "rate_limited",
                    "تعداد درخواست‌ها زیاد است؛ کمی بعد دوباره تلاش کن.",
                ),
                {"Retry-After": "60"},
            )

        limit = self._limit(params, DEFAULT_LIMIT, self.settings["max_limit"])
        offset = max(0, self._int_param(params, "offset", 0))

        # GET /v1/meta?anime=...&season=...&part=...
        if path == "/v1/meta":
            anime = (params.get("anime") or [""])[0].strip()
            season = (params.get("season") or [""])[0].strip()
            part = (params.get("part") or [""])[0].strip()
            if not anime:
                return response(
                    400,
                    error_body("bad_request", "پارامتر anime الزامی است."),
                )
            meta = self.storage.meta_by_key(anime, season, part)
            if not meta:
                return response(
                    404,
                    error_body(
                        "not_found",
                        "متادیتایی برای این انیمه ثبت نشده است.",
                        anime=anime,
                        season=season,
                        part=part,
                    ),
                )
            return response(200, {"found": True, "meta": meta})

        # GET /v1/meta/list?query=&limit=&offset=
        if path == "/v1/meta/list":
            query = (params.get("query") or [""])[0].strip()
            items = self.storage.meta_list(query, limit, offset)
            total = self.storage.meta_count(query)
            return response(
                200,
                {
                    "total": total,
                    "items": items,
                    "limit": limit,
                    "offset": offset,
                },
            )

        # GET /v1/posts?status=&limit=&offset=
        if path == "/v1/posts":
            status = (params.get("status") or [""])[0].strip()
            items = self.storage.post_list(status, limit, offset)
            total = self.storage.post_count(status)
            return response(
                200,
                {
                    "total": total,
                    "items": items,
                    "limit": limit,
                    "offset": offset,
                },
            )

        # GET /v1/posts/<code>
        if path.startswith("/v1/posts/"):
            code = unquote(path[len("/v1/posts/"):]).strip()
            post = self.storage.post_by_code(code)
            if not post:
                return response(
                    404,
                    error_body(
                        "not_found",
                        "پستی با این شناسه پیدا نشد.",
                        code=code,
                    ),
                )
            return response(200, {"found": True, "post": post})

        return response(
            404,
            error_body("not_found", "مسیر موردنظر وجود ندارد."),
        )

    # ------------------------------------------------------------------
    #  پارامترها
    # ------------------------------------------------------------------
    def _limit(self, params: Dict[str, list], default: int, max_limit: int) -> int:
        raw = (params.get("limit") or [""])[0].strip()
        if not raw.isdigit():
            return default
        value = int(raw)
        return max(1, min(value, max_limit))

    @staticmethod
    def _int_param(params: Dict[str, list], name: str, default: int) -> int:
        raw = (params.get(name) or [""])[0].strip()
        if not raw.isdigit():
            return default
        return int(raw)


class RateLimiter:
    def __init__(self, per_minute: int) -> None:
        self.per_minute = max(1, int(per_minute))
        self._hits: Dict[str, list] = {}

    def allow(self, key: str) -> bool:
        now = time.time()
        cutoff = now - 60
        hits = [stamp for stamp in self._hits.get(key, []) if stamp >= cutoff]
        if len(hits) >= self.per_minute:
            self._hits[key] = hits
            return False
        hits.append(now)
        self._hits[key] = hits
        return True


def build_server(
    host: Optional[str] = None,
    port: Optional[int] = None,
    storage: Optional[store.Storage] = None,
) -> ThreadingHTTPServer:
    settings = load_settings()
    if host:
        settings["host"] = host
    if port:
        settings["port"] = int(port)

    ApiHandler.storage = storage or store.Storage(settings["db_path"])
    ApiHandler.settings = settings
    ApiHandler.limiter = RateLimiter(settings["rate_limit_per_minute"])

    return ThreadingHTTPServer((settings["host"], settings["port"]), ApiHandler)


def main() -> int:
    logging.basicConfig(
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        level=logging.INFO,
    )
    settings = load_settings()
    httpd = build_server()
    logger.info(
        "POPFlow API روی %s:%s (دیتابیس: %s) در حال اجراست...",
        settings["host"],
        settings["port"],
        settings["db_path"],
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        logger.info("سرور API متوقف شد.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())