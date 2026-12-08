import time

import pytest
from pydantic import SecretStr

from app.api import auth
from app.core.settings import get_settings


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    s = get_settings()
    monkeypatch.setattr(s, "admin_password", SecretStr("hunter2-but-longer"))
    monkeypatch.setattr(s, "session_secret", SecretStr("x" * 40))
    return s


def test_token_roundtrip(configured) -> None:  # type: ignore[no-untyped-def]
    tok = auth.make_token()
    assert auth.valid_token(tok)
    assert not auth.valid_token(tok + "0")
    assert not auth.valid_token(None)


def test_expiry_and_far_future_rejected(configured) -> None:  # type: ignore[no-untyped-def]
    assert not auth.valid_token(auth.make_token(now=time.time() - 2 * auth.MAX_AGE))
    far = str(int(time.time() + 3 * 365 * 86400))
    assert not auth.valid_token(f"{far}.{auth._sign(far)}")


def test_password_change_invalidates_tokens(configured, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    tok = auth.make_token()
    monkeypatch.setattr(configured, "admin_password", SecretStr("another-password"))
    assert not auth.valid_token(tok)


def test_weak_secret_refused(configured, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(configured, "session_secret", SecretStr("change-me"))
    with pytest.raises(auth.WeakSessionSecret):
        auth.check_auth_config()


def test_no_auth_without_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_password", None)
    assert not auth.auth_enabled()
    auth.check_auth_config()
