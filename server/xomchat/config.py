"""Cấu hình ứng dụng, đọc từ biến môi trường."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

DEFAULT_DB_URL = "sqlite+aiosqlite:///./xomchat.db"


def normalize_db_url(value: str) -> str:
    """Chuẩn hoá giá trị ``XOMCHAT_DB`` thành URL SQLAlchemy.

    Chấp nhận cả hai dạng: URL đầy đủ (có ``://``, giữ nguyên) hoặc đường dẫn
    file SQLite (tự ghép tiền tố ``sqlite+aiosqlite:///``). Ví dụ
    ``/tmp/x.db`` -> ``sqlite+aiosqlite:////tmp/x.db``.
    """
    if "://" in value:
        return value
    return f"sqlite+aiosqlite:///{value}"


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValueError(
            f"Biến môi trường {name} phải là số nguyên, nhận được {raw!r}"
        ) from None


@dataclass
class Settings:
    """Cấu hình chạy của XómChat.

    Biến môi trường: ``XOMCHAT_DB`` (URL hoặc đường dẫn file, xem
    :func:`normalize_db_url`), ``XOMCHAT_STATIC`` (thư mục build của web, mặc
    định ``None`` = không phục vụ file tĩnh), ``XOMCHAT_CORS`` (danh sách origin
    cách nhau dấu phẩy).
    """

    db_url: str = DEFAULT_DB_URL
    static_dir: str | None = None
    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:5173"])
    token_ttl_days: int = 7
    max_ws_frame: int = 65536
    msg_rate: float = 5.0  # số tin/giây được nạp lại cho mỗi user
    msg_burst: int = 10  # dung lượng xô token (số tin tối đa gửi dồn)
    buzz_cooldown: float = 10.0  # giây giữa hai lần BUZZ của một người
    login_window: float = 300.0  # cửa sổ (giây) đếm lần đăng nhập sai
    login_max_per_user: int = 5  # lần sai tối đa cho mỗi cặp (IP, username)
    login_max_per_ip: int = 30  # lần sai tối đa cho mỗi IP

    @classmethod
    def from_env(cls) -> Settings:
        """Tạo Settings từ biến môi trường, thiếu thì dùng mặc định."""
        cors_raw = os.environ.get("XOMCHAT_CORS", "http://localhost:5173")
        origins = [o.strip() for o in cors_raw.split(",") if o.strip()]
        return cls(
            db_url=normalize_db_url(os.environ.get("XOMCHAT_DB") or DEFAULT_DB_URL),
            static_dir=os.environ.get("XOMCHAT_STATIC") or None,
            cors_origins=origins,
            token_ttl_days=_env_int("XOMCHAT_TOKEN_TTL_DAYS", 7),
        )
