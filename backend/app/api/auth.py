"""Single admin login (ADMIN_PASSWORD → signed httpOnly cookie). Disabled when ADMIN_PASSWORD is unset."""

from __future__ import annotations

import hashlib
import hmac
import time

from fastapi import HTTPException, Request, status

from app.core.settings import get_settings

COOKIE = "triage_session"
MAX_AGE = 12 * 3600


def auth_enabled() -> bool:
    pw = get_settings().admin_password
    return bool(pw and pw.get_secret_value())


def _sign(payload: str) -> str:
    key = get_settings().session_secret.get_secret_value().encode()
    return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()


def make_token(now: float | None = None) -> str:
    exp = str(int((now or time.time()) + MAX_AGE))
    return f"{exp}.{_sign(exp)}"


def valid_token(token: str | None, now: float | None = None) -> bool:
    if not token or "." not in token:
        return False
    exp, sig = token.split(".", 1)
    if not hmac.compare_digest(sig, _sign(exp)):
        return False
    return exp.isdigit() and int(exp) > (now or time.time())


def check_password(pw: str) -> bool:
    expected = get_settings().admin_password
    return bool(expected) and hmac.compare_digest(pw.encode(), expected.get_secret_value().encode())  # type: ignore[union-attr]


async def require_auth(request: Request) -> None:
    if not auth_enabled():
        return
    if valid_token(request.cookies.get(COOKIE)):
        return
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "login required")
