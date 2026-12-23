"""Lỗi nghiệp vụ dùng chung cho tầng services, API và WebSocket.

Services ném các exception này (không biết gì về HTTP). Tầng ``api`` chuyển
thành mã HTTP + JSON ``{"detail": {"code", "message"}}``; tầng ``realtime``
chuyển thành frame ``error``.
"""

from __future__ import annotations


class AppError(Exception):
    """Lỗi nghiệp vụ cơ sở: mã lỗi máy đọc được, thông điệp tiếng Việt, mã HTTP."""

    default_code = "internal"
    default_message = "Đã xảy ra lỗi."
    default_status = 500

    def __init__(
        self,
        code: str | None = None,
        message: str | None = None,
        http_status: int | None = None,
    ) -> None:
        self.code = code or self.default_code
        self.message = message or self.default_message
        self.http_status = http_status or self.default_status
        super().__init__(self.message)

    def to_dict(self) -> dict[str, str]:
        """Dạng JSON ``{"code", "message"}`` dùng trong body lỗi và frame error."""
        return {"code": self.code, "message": self.message}


class _PresetError(AppError):
    """Lớp con có sẵn mã lỗi/HTTP; chỉ cần truyền ``message`` (tuỳ chọn)."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message=message)


class BadRequest(_PresetError):
    """400 - dữ liệu gửi lên không hợp lệ."""

    default_code = "bad_request"
    default_message = "Yêu cầu không hợp lệ."
    default_status = 400


class Unauthorized(_PresetError):
    """401 - chưa đăng nhập, token sai hoặc hết hạn."""

    default_code = "unauthorized"
    default_message = "Bạn chưa đăng nhập hoặc phiên đã hết hạn."
    default_status = 401


class Forbidden(_PresetError):
    """403 - không có quyền thực hiện thao tác."""

    default_code = "forbidden"
    default_message = "Bạn không có quyền thực hiện thao tác này."
    default_status = 403


class NotFound(_PresetError):
    """404 - không tìm thấy đối tượng."""

    default_code = "not_found"
    default_message = "Không tìm thấy dữ liệu yêu cầu."
    default_status = 404


class Conflict(_PresetError):
    """409 - xung đột trạng thái (ví dụ tên đăng nhập đã tồn tại)."""

    default_code = "conflict"
    default_message = "Dữ liệu đã tồn tại hoặc xung đột."
    default_status = 409


class RateLimited(_PresetError):
    """429 - thao tác quá nhanh."""

    default_code = "rate_limited"
    default_message = "Bạn thao tác quá nhanh, hãy thử lại sau."
    default_status = 429
