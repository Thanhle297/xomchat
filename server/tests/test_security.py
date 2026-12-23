"""Kiểm thử băm mật khẩu, token, màu avatar, lỗi và cấu hình."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from xomchat.config import Settings, normalize_db_url
from xomchat.errors import (
    AppError,
    BadRequest,
    Conflict,
    Forbidden,
    NotFound,
    RateLimited,
    Unauthorized,
)
from xomchat.schemas import (
    LoginIn,
    MessageIn,
    MessageOut,
    ProfilePatch,
    RegisterIn,
    WsFrame,
)
from xomchat.security import (
    AVATAR_COLORS,
    avatar_color,
    hash_password,
    new_token,
    verify_password,
)


def test_hash_and_verify_correct_password():
    pw_hash, salt = hash_password("matkhau123")
    assert verify_password("matkhau123", pw_hash, salt)


def test_verify_rejects_wrong_password():
    pw_hash, salt = hash_password("matkhau123")
    assert not verify_password("matkhau124", pw_hash, salt)
    assert not verify_password("", pw_hash, salt)


def test_same_password_gets_different_salt_and_hash():
    h1, s1 = hash_password("abcdef")
    h2, s2 = hash_password("abcdef")
    assert s1 != s2 and h1 != h2
    assert len(bytes.fromhex(s1)) == 16
    assert len(bytes.fromhex(h1)) == 64


def test_verify_handles_corrupt_stored_values():
    assert not verify_password("x", "không-phải-hex", "zz")


def test_tokens_are_unique_and_long_enough():
    tokens = {new_token() for _ in range(50)}
    assert len(tokens) == 50
    assert all(len(t) >= 43 for t in tokens)


def test_avatar_color_is_stable_and_from_palette():
    assert avatar_color("an") == avatar_color("an")
    assert avatar_color("binh") in AVATAR_COLORS


def test_app_errors_carry_code_status_and_message():
    cases = {
        BadRequest: (400, "bad_request"),
        Unauthorized: (401, "unauthorized"),
        Forbidden: (403, "forbidden"),
        NotFound: (404, "not_found"),
        Conflict: (409, "conflict"),
        RateLimited: (429, "rate_limited"),
    }
    for cls, (status, code) in cases.items():
        err = cls("Thông điệp riêng")
        assert isinstance(err, AppError)
        assert (err.http_status, err.code) == (status, code)
        assert err.to_dict() == {"code": code, "message": "Thông điệp riêng"}
        assert cls().message  # có thông điệp mặc định tiếng Việt


def test_settings_defaults_and_env(monkeypatch):
    for name in ("XOMCHAT_DB", "XOMCHAT_STATIC", "XOMCHAT_CORS"):
        monkeypatch.delenv(name, raising=False)
    s = Settings.from_env()
    assert s.db_url == "sqlite+aiosqlite:///./xomchat.db"
    assert s.static_dir is None
    assert s.cors_origins == ["http://localhost:5173"]
    assert (s.token_ttl_days, s.max_ws_frame) == (7, 65536)
    assert (s.msg_rate, s.msg_burst, s.buzz_cooldown) == (5, 10, 10)

    monkeypatch.setenv("XOMCHAT_DB", "/tmp/x.db")
    monkeypatch.setenv("XOMCHAT_STATIC", "web/dist")
    assert Settings.from_env().db_url == "sqlite+aiosqlite:////tmp/x.db"
    assert Settings.from_env().static_dir == "web/dist"


def test_normalize_db_url_keeps_full_url():
    url = "sqlite+aiosqlite:///:memory:"
    assert normalize_db_url(url) == url


@pytest.mark.parametrize(
    "username", ["ab", "a" * 21, "Hoa", "hoa an", "hoa-an", "hoà", ""]
)
def test_register_rejects_bad_username(username):
    with pytest.raises(ValidationError):
        RegisterIn(username=username, password="123456", display_name="Hoa")


def test_register_accepts_valid_and_rejects_bad_password_or_name():
    ok = RegisterIn(username="hoa_01", password="123456", display_name=" Hoa ")
    assert ok.display_name == "Hoa"
    with pytest.raises(ValidationError):
        RegisterIn(username="hoa", password="12345", display_name="Hoa")
    with pytest.raises(ValidationError):
        RegisterIn(username="hoa", password="123456", display_name="   ")
    with pytest.raises(ValidationError):
        RegisterIn(username="hoa", password="123456", display_name="x" * 41)


def test_message_and_profile_limits():
    with pytest.raises(ValidationError):
        MessageIn(text="")
    with pytest.raises(ValidationError):
        MessageIn(text="   ")
    with pytest.raises(ValidationError):
        MessageIn(text="x" * 2001)
    assert MessageIn(text="x" * 2000).client_msg_id is None
    with pytest.raises(ValidationError):
        ProfilePatch(status_msg="x" * 101)
    assert ProfilePatch().model_dump(exclude_none=True) == {}
    assert LoginIn(username="a", password="b").username == "a"


def test_message_out_serializes_iso_utc():
    from datetime import datetime

    msg = MessageOut(id=1, conv_id=2, sender="an", text="hi",
                     created_at=datetime(2026, 1, 2, 3, 4, 5))
    dumped = msg.model_dump(mode="json")
    assert dumped["created_at"] == "2026-01-02T03:04:05Z"
    assert dumped["kind"] == "text" and dumped["client_msg_id"] is None


def test_ws_frame_defaults():
    frame = WsFrame.model_validate({"type": "ping"})
    assert frame.id is None and frame.data == {}
    with pytest.raises(ValidationError):
        WsFrame.model_validate({"data": {}})
