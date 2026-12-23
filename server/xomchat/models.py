"""Mô hình ORM (SQLAlchemy 2.0) cho lược đồ CSDL của XómChat.

Mọi mốc thời gian lưu theo UTC; SQLite không có kiểu datetime có múi giờ nên
dùng :class:`UtcDateTime` để luôn đọc ra giá trị ``tzinfo=UTC``.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

DEFAULT_GROUP_NAME = "Bạn bè"


def utcnow() -> datetime:
    """Thời điểm hiện tại, UTC, có múi giờ."""
    return datetime.now(timezone.utc)


class UtcDateTime(TypeDecorator):
    """Lưu datetime dạng UTC không múi giờ, đọc ra dạng UTC có múi giờ."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value  # coi như đã là UTC
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)


class Base(DeclarativeBase):
    """Lớp cơ sở khai báo của mọi bảng."""


class User(Base):
    """Tài khoản người dùng."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(40))
    pw_hash: Mapped[str] = mapped_column(String(256))
    salt: Mapped[str] = mapped_column(String(64))
    status_msg: Mapped[str] = mapped_column(String(100), default="")
    avatar_color: Mapped[str] = mapped_column(String(9), default="#2a9d8f")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class AuthSession(Base):
    """Phiên đăng nhập: token ngẫu nhiên có hạn (mặc định 7 ngày)."""

    __tablename__ = "sessions"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)


class Buddy(Base):
    """Quan hệ bạn bè. Lời mời = 1 dòng ``pending`` từ người mời; khi chấp nhận
    có 2 dòng ``accepted`` (mỗi chiều một dòng)."""

    __tablename__ = "buddies"
    __table_args__ = (
        CheckConstraint("state IN ('pending', 'accepted')", name="ck_buddy_state"),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    buddy_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    state: Mapped[str] = mapped_column(String(10), default="pending")
    group_name: Mapped[str] = mapped_column(String(40), default=DEFAULT_GROUP_NAME)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class Conversation(Base):
    """Hội thoại: ``dm`` (1-1), ``group`` (nhóm riêng) hoặc ``room`` (cộng đồng).

    ``dm_key`` = ``"<id nhỏ>:<id lớn>"`` đảm bảo mỗi cặp người chỉ có một dm.
    """

    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint("kind IN ('dm', 'group', 'room')", name="ck_conv_kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), index=True)
    name: Mapped[str] = mapped_column(String(50), default="")
    topic: Mapped[str] = mapped_column(String(200), default="")
    category: Mapped[str] = mapped_column(String(40), default="")
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    dm_key: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class Member(Base):
    """Thành viên của hội thoại, kèm mốc đã đọc tới tin nào (``last_read_id``)."""

    __tablename__ = "members"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'member')", name="ck_member_role"),
    )

    conv_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(10), default="member")
    last_read_id: Mapped[int] = mapped_column(Integer, default=0)
    joined_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class Message(Base):
    """Tin nhắn. ``sender_id`` rỗng với tin hệ thống."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("kind IN ('text', 'system', 'buzz')", name="ck_msg_kind"),
        Index("ix_messages_conv_id_id", "conv_id", "id"),
        {"sqlite_autoincrement": True},  # id không bao giờ được tái sử dụng
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conv_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    sender_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(10), default="text")
    text: Mapped[str] = mapped_column(Text, default="")
    client_msg_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
