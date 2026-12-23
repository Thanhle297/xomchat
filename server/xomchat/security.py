"""Băm mật khẩu, sinh token phiên và chọn màu avatar."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import zlib

# Tham số scrypt: n=2**14, r=8, p=1 (cần ~16 MiB RAM, mặc định maxmem 32 MiB đủ).
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 64}
_SALT_BYTES = 16

# Bảng màu avatar riêng của XómChat.
AVATAR_COLORS = [
    "#e76f51",
    "#f4a261",
    "#e9c46a",
    "#2a9d8f",
    "#264653",
    "#8ab17d",
    "#6d597a",
    "#b56576",
    "#355070",
    "#43aa8b",
]


def _derive(password: str, salt: bytes) -> bytes:
    # surrogatepass: ký tự surrogate lẻ (từ JSON) vẫn mã hoá được, không ném lỗi.
    raw = password.encode("utf-8", "surrogatepass")
    return hashlib.scrypt(raw, salt=salt, **_SCRYPT)


def hash_password(password: str) -> tuple[str, str]:
    """Băm mật khẩu bằng scrypt với salt ngẫu nhiên 16 byte.

    Trả về ``(pw_hash_hex, salt_hex)`` để lưu vào hai cột của bảng ``users``.
    """
    salt = os.urandom(_SALT_BYTES)
    return _derive(password, salt).hex(), salt.hex()


def verify_password(password: str, pw_hash: str, salt: str) -> bool:
    """Kiểm tra mật khẩu; so sánh hằng thời gian bằng ``hmac.compare_digest``."""
    try:
        expected = bytes.fromhex(pw_hash)
        salt_bytes = bytes.fromhex(salt)
    except ValueError:
        return False
    return hmac.compare_digest(_derive(password, salt_bytes), expected)


def new_token() -> str:
    """Sinh token phiên ngẫu nhiên an toàn mật mã (~43 ký tự URL-safe)."""
    return secrets.token_urlsafe(32)


def avatar_color(username: str) -> str:
    """Chọn màu avatar ổn định theo username (cùng tên -> cùng màu)."""
    return AVATAR_COLORS[zlib.crc32(username.encode("utf-8")) % len(AVATAR_COLORS)]
