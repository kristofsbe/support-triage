"""Single admin login (ADMIN_PASSWORD → signed httpOnly cookie). Disabled when ADMIN_PASSWORD is unset."""

from __future__ import annotations

import hashlib
import hmac
import time

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.api.schemas import LoginRequest, MeResponse
from app.core.settings import get_settings

COOKIE = "triage_session"
MAX_AGE = 12 * 3600


def auth_enabled() -> bool:
    pw = get_settings().admin_password
    return bool(pw and pw.get_secret_value())


WEAK_SECRETS = frozenset({"", "dev-only-change-me", "change-me", "changeme", "secret"})


class WeakSessionSecret(RuntimeError):
    pass


def check_auth_config() -> None:
    """Refuse to run with auth on and a default/short session secret (cookies could be forged)."""
    s = get_settings()
    if auth_enabled():
        secret = s.session_secret.get_secret_value()
        if secret in WEAK_SECRETS or len(secret) < 32:
            raise WeakSessionSecret(
                "ADMIN_PASSWORD is set but SESSION_SECRET is a default or shorter than 32 characters"
            )


def _key() -> bytes:
    """Signing key = session secret + a hash of the admin password, so changing the password logs everyone out."""
    s = get_settings()
    pw = s.admin_password.get_secret_value() if s.admin_password else ""
    return s.session_secret.get_secret_value().encode() + hashlib.sha256(pw.encode()).digest()


def _sign(payload: str) -> str:
    return hmac.new(_key(), payload.encode(), hashlib.sha256).hexdigest()


def make_token(now: float | None = None) -> str:
    exp = str(int((now or time.time()) + MAX_AGE))
    return f"{exp}.{_sign(exp)}"


def valid_token(token: str | None, now: float | None = None) -> bool:
    if not token or "." not in token:
        return False
    exp, sig = token.split(".", 1)
    if not hmac.compare_digest(sig, _sign(exp)):
        return False
    if not exp.isdigit():
        return False
    t = now or time.time()
    return t < int(exp) <= t + MAX_AGE + 60


def check_password(pw: str) -> bool:
    expected = get_settings().admin_password
    return bool(expected) and hmac.compare_digest(pw.encode(), expected.get_secret_value().encode())  # type: ignore[union-attr]


async def require_auth(request: Request) -> None:
    if not auth_enabled():
        return
    if valid_token(request.cookies.get(COOKIE)):
        return
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "login required")


# ---- routes (public) ----
router = APIRouter(prefix="/v1/auth", tags=["auth"])


@router.post("/login", response_model=MeResponse)
async def login(body: LoginRequest, response: Response) -> MeResponse:
    if not auth_enabled():
        return MeResponse(authenticated=True, auth_enabled=False)
    if not check_password(body.password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong password")
    response.set_cookie(
        COOKIE,
        make_token(),
        max_age=MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=get_settings().env == "prod",
    )
    return MeResponse(authenticated=True, auth_enabled=True)


@router.post("/logout", response_model=MeResponse)
async def logout(response: Response) -> MeResponse:
    response.delete_cookie(COOKIE)
    return MeResponse(authenticated=False, auth_enabled=auth_enabled())


@router.get("/me", response_model=MeResponse)
async def me(request: Request) -> MeResponse:
    ok = (not auth_enabled()) or valid_token(request.cookies.get(COOKIE))
    return MeResponse(authenticated=ok, auth_enabled=auth_enabled())
