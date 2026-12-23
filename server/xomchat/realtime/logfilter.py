"""Che token trong log của uvicorn.

Trình duyệt không gắn được header ``Authorization`` cho WebSocket nên token đi
trong query ``/ws?token=...``; uvicorn ghi nguyên đường dẫn đó vào log
(``"WebSocket /ws?token=... [accepted]"``) nên phải che trước khi in ra.
"""

from __future__ import annotations

import logging
import re

_TOKEN = re.compile(r"(\btoken=)[^&\s\"']+")

# Logger của uvicorn có thể ghi dòng chứa URL: dòng WS đi qua ``uvicorn.error``,
# dòng HTTP đi qua ``uvicorn.access``.
LOGGER_NAMES = ("uvicorn.error", "uvicorn.access")


def redact(text: str) -> str:
    """Thay giá trị ``token=<...>`` bằng ``token=***``."""
    return _TOKEN.sub(r"\1***", text)


class RedactTokenFilter(logging.Filter):
    """``logging.Filter`` che token trong thông điệp của bản ghi."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if "token=" in message:
            record.msg = redact(message)
            record.args = ()
        return True


def install() -> None:
    """Gắn filter vào các logger của uvicorn (gọi lại nhiều lần vẫn an toàn).

    Gọi khi ``create_app`` chạy, tức là cả khi chạy bằng ``python -m xomchat``
    lẫn ``uvicorn xomchat.main:app`` (uvicorn cấu hình logging trước khi import
    app và không xoá filter đã có).
    """
    for name in LOGGER_NAMES:
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactTokenFilter) for f in logger.filters):
            logger.addFilter(RedactTokenFilter())
