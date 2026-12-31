"""توکن‌های API فقط‌خواندنی — هش PBKDF2 در دیتابیس؛ خام فقط یک‌بار نمایش داده می‌شود."""

import hashlib
import hmac
import secrets
import uuid
from typing import Any, Dict, List, Optional, Tuple

_ITERATIONS = 120_000


def _hash_token(raw: str, salt: bytes) -> str:
    digest = hashlib.pbkdf2_hmac(
        "sha256", raw.encode("utf-8"), salt, _ITERATIONS
    )
    return f"{salt.hex()}${digest.hex()}"


def create_token(db, label: str = "") -> Tuple[str, Dict[str, Any]]:
    raw = "pf_" + secrets.token_urlsafe(32)
    token_id = uuid.uuid4().hex[:12]
    salt = secrets.token_bytes(16)

    with db.connect() as connection:
        connection.execute(
            "INSERT INTO api_tokens (id, token_hash, label) VALUES (?, ?, ?)",
            (token_id, _hash_token(raw, salt), (label or "").strip()),
        )

    return raw, {"id": token_id, "label": (label or "").strip()}


def verify_token(db, raw: Optional[str]) -> Optional[Dict[str, Any]]:
    if not raw:
        return None

    with db.connect() as connection:
        rows = connection.execute(
            "SELECT * FROM api_tokens WHERE revoked_at IS NULL"
        ).fetchall()

    for row in rows:
        try:
            salt_hex, digest_hex = row["token_hash"].split("$", 1)
            salt = bytes.fromhex(salt_hex)
        except (ValueError, AttributeError):
            continue
        candidate = hashlib.pbkdf2_hmac(
            "sha256", raw.encode("utf-8"), salt, _ITERATIONS
        ).hex()
        if hmac.compare_digest(candidate, digest_hex):
            return dict(row)
    return None


def list_tokens(db) -> List[Dict[str, Any]]:
    with db.connect() as connection:
        rows = connection.execute(
            "SELECT id, label, created_at, revoked_at FROM api_tokens"
            " ORDER BY created_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def revoke_token(db, token_id: str) -> bool:
    with db.connect() as connection:
        cursor = connection.execute(
            "UPDATE api_tokens SET revoked_at = CURRENT_TIMESTAMP"
            " WHERE id = ? AND revoked_at IS NULL",
            (str(token_id),),
        )
        return cursor.rowcount > 0