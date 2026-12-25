"""Echo WebSocket bằng FastAPI (đường dẫn ``/ws``), chạy trên uvicorn.

Nguyên lý: uvicorn (máy chủ ASGI) lo phần mạng và giao thức; FastAPI định tuyến
kết nối tới hàm xử lý, hàm này ``accept`` rồi lặp nhận/gửi.

Ưu điểm: chung một ứng dụng với REST API (cách XómChat dùng), định tuyến và kiểm
tra dữ liệu có sẵn.
Nhược điểm: nhiều tầng hơn nên tốn thêm một ít cho mỗi thông điệp.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from demos.ws_common import run_text_client, start_asgi_in_background

log = logging.getLogger("demos")


async def echo(websocket: WebSocket) -> None:
    """Trả lại thông điệp chữ hoặc nhị phân cho đúng người gửi."""
    await websocket.accept()
    log.info("ws-fastapi: có client mới")
    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("text") is not None:
                await websocket.send_text(message["text"])
            else:
                await websocket.send_bytes(message["bytes"])
    except WebSocketDisconnect:
        pass  # client ngắt đúng lúc đang gửi trả


def create_app() -> FastAPI:
    """Tạo ứng dụng chỉ có một route WebSocket."""
    app = FastAPI()
    app.add_api_websocket_route("/ws", echo)
    return app


def start_server_in_background(
    host: str = "127.0.0.1", port: int = 0
) -> tuple[Callable[[], None], int]:
    """Chạy server trong luồng nền, trả ``(stop_fn, cổng thật)``."""
    return start_asgi_in_background(create_app(), host, port)


def run_client(host: str, port: int) -> None:
    """Gửi từng dòng stdin tới server và in phản hồi."""
    run_text_client(host, port, "/ws")
