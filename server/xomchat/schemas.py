"""Mô hình Pydantic v2 cho body request, response REST và frame WebSocket.

Tên trường bám đúng đặc tả trong ``docs/PROTOCOL.md``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

USERNAME_PATTERN = r"^[a-z0-9_]+$"
# Số nguyên lớn nhất SQLite lưu được (64 bit có dấu); id vượt quá bị từ chối.
MAX_ID = 2**63 - 1

# --- Kiểu dùng lại -------------------------------------------------------

UserStatus = Literal["online", "away", "busy", "offline"]
# Trạng thái nhìn từ chính mình: thêm ``invisible`` (người khác thấy là offline).
MeStatus = Literal["online", "away", "busy", "invisible", "offline"]
ConvKind = Literal["dm", "group", "room"]
MessageKind = Literal["text", "system", "buzz"]


def _nonblank(value: str) -> str:
    """Cắt khoảng trắng hai đầu và từ chối chuỗi rỗng."""
    value = value.strip()
    if not value:
        raise ValueError("không được để trống")
    return value


# --- Request body --------------------------------------------------------


class RegisterIn(BaseModel):
    """Đăng ký tài khoản."""

    username: str = Field(min_length=3, max_length=20, pattern=USERNAME_PATTERN)
    password: str = Field(min_length=6, max_length=128)
    display_name: str = Field(min_length=1, max_length=40)

    _strip_name = field_validator("display_name")(_nonblank)


class LoginIn(BaseModel):
    """Đăng nhập."""

    username: str = Field(min_length=1, max_length=20)
    password: str = Field(min_length=1, max_length=128)


class ProfilePatch(BaseModel):
    """Sửa hồ sơ; trường không gửi thì giữ nguyên."""

    display_name: str | None = Field(default=None, min_length=1, max_length=40)
    status_msg: str | None = Field(default=None, max_length=100)

    @field_validator("display_name")
    @classmethod
    def _name_not_blank(cls, value: str | None) -> str | None:
        return None if value is None else _nonblank(value)


class BuddyRequestIn(BaseModel):
    """Gửi lời mời kết bạn."""

    username: str = Field(min_length=1, max_length=20)


class DmOpenIn(BaseModel):
    """Mở (hoặc tạo) hội thoại 1-1 với một người bạn."""

    username: str = Field(min_length=1, max_length=20)


class GroupCreateIn(BaseModel):
    """Tạo nhóm riêng và mời các bạn bè vào."""

    name: str = Field(min_length=1, max_length=50)
    members: list[str] = Field(default_factory=list, max_length=50)

    _strip_name = field_validator("name")(_nonblank)


class InviteIn(BaseModel):
    """Mời thêm một người vào nhóm."""

    username: str = Field(min_length=1, max_length=20)


class RoomCreateIn(BaseModel):
    """Tạo phòng cộng đồng."""

    name: str = Field(min_length=1, max_length=50)
    topic: str = Field(default="", max_length=200)
    category: str = Field(default="Chung", min_length=1, max_length=40)

    _strip_name = field_validator("name")(_nonblank)


class MessageIn(BaseModel):
    """Gửi tin nhắn văn bản qua REST."""

    text: str = Field(min_length=1, max_length=2000)
    client_msg_id: str | None = Field(default=None, max_length=64)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        """Giữ nguyên nội dung (kể cả thụt lề khi dán code); chỉ từ chối chuỗi
        toàn khoảng trắng."""
        if not value.strip():
            raise ValueError("không được để trống")
        return value


class ReadIn(BaseModel):
    """Đánh dấu đã đọc tới tin ``last_id``."""

    last_id: int = Field(ge=0)


# --- Response ------------------------------------------------------------


class _Out(BaseModel):
    """Cơ sở cho response: cho phép dựng từ đối tượng ORM."""

    model_config = ConfigDict(from_attributes=True)


class UserOut(_Out):
    """Người dùng. ``status`` không bao giờ là ``invisible`` với người khác."""

    username: str
    display_name: str
    status: UserStatus = "offline"
    status_msg: str = ""
    avatar_color: str = "#2a9d8f"


class MeOut(UserOut):
    """Thông tin của *chính mình*: như ``UserOut`` nhưng ``status`` có thể là
    ``invisible`` (trạng thái thật đã chọn)."""

    status: MeStatus = "offline"  # type: ignore[assignment]


class BuddyOut(UserOut):
    """Bạn bè = User + nhóm bạn bè (``group_name``)."""

    group_name: str = "Bạn bè"


class MessageOut(_Out):
    """Tin nhắn; ``created_at`` xuất ISO-8601 UTC (hậu tố ``Z``)."""

    id: int
    conv_id: int
    sender: str | None = None
    kind: MessageKind = "text"
    text: str = ""
    created_at: datetime
    client_msg_id: str | None = None

    @field_validator("created_at")
    @classmethod
    def _as_utc(cls, value: datetime) -> datetime:
        """Datetime không múi giờ được coi là UTC; có múi giờ thì đổi sang UTC."""
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class ConversationOut(_Out):
    """Hội thoại kèm tin cuối và số tin chưa đọc."""

    id: int
    kind: ConvKind
    name: str = ""
    topic: str = ""
    category: str = ""
    members: list[str] = Field(default_factory=list)
    last_message: MessageOut | None = None
    unread: int = 0


class RoomOut(_Out):
    """Phòng cộng đồng trong danh sách khám phá."""

    id: int
    name: str
    topic: str = ""
    category: str = ""
    online_count: int = 0
    member_count: int = 0


class TokenOut(_Out):
    """Kết quả đăng ký/đăng nhập."""

    token: str
    user: MeOut


class BuddyListOut(_Out):
    """Danh sách bạn bè, lời mời đến và lời mời đã gửi."""

    buddies: list[BuddyOut] = Field(default_factory=list)
    incoming: list[UserOut] = Field(default_factory=list)
    outgoing: list[UserOut] = Field(default_factory=list)


class RoomJoinOut(_Out):
    """Kết quả vào phòng: hội thoại và danh sách thành viên."""

    conversation: ConversationOut
    members: list[UserOut] = Field(default_factory=list)


# --- Frame WebSocket -----------------------------------------------------


class WsFrame(BaseModel):
    """Frame client -> server: ``{"type", "id", "data"}``."""

    type: str = Field(min_length=1, max_length=40)
    id: str | None = Field(default=None, max_length=64)
    data: dict[str, Any] = Field(default_factory=dict)


class WsAck(BaseModel):
    """Phản hồi thành công của một lệnh: ``{"type": "ack", "id", "data"}``."""

    type: Literal["ack"] = "ack"
    id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class WsError(BaseModel):
    """Phản hồi lỗi: ``{"type": "error", "id", "code", "message"}``."""

    type: Literal["error"] = "error"
    id: str | None = None
    code: str
    message: str


class WsEvent(BaseModel):
    """Sự kiện đẩy từ server (không có ``id``): ``{"type", "data"}``."""

    type: str
    data: dict[str, Any] = Field(default_factory=dict)
