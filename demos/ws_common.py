"""Phần dùng chung của ba demo echo WebSocket.

Nguyên lý: WebSocket bắt đầu bằng một yêu cầu HTTP xin "nâng cấp", sau đó hai
bên trao đổi các khung (frame) hai chiều trên cùng kết nối TCP, giữ nguyên ranh
giới thông điệp. FastAPI và Socket.IO là ứng dụng ASGI nên cần một máy chủ ASGI
(uvicorn); demo chạy nó trong luồng nền để chương trình gọi và test điều khiển
được.

Ưu điểm so với socket thô: không phải tự đóng khung, dùng được từ trình duyệt.
Nhược điểm: thêm chi phí bắt tay HTTP và phụ thuộc thư viện.
"""

from __future__ import annotations

import asyncio
import inspect
import socket
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from websockets.exceptions import WebSocketException
from websockets.sync.client import ClientConnection, connect

# Thời gian tối đa chờ một phản hồi echo (giây).
REPLY_TIMEOUT = 2.0
# Hàng đợi kết nối chờ accept: ba server phải bằng nhau để so sánh công bằng.
BACKLOG = 512


def bind_socket(host: str, port: int) -> socket.socket:
    """Mở socket đang nghe; cổng bận thì ném ``OSError`` ngay."""
    return socket.create_server((host, port), backlog=BACKLOG)


def _make_server(app):
    """Cấu hình uvicorn: không nén, không tự in log."""
    import uvicorn

    config = uvicorn.Config(
        app,
        backlog=BACKLOG,
        log_config=None,
        log_level="warning",
        access_log=False,
        lifespan="off",
        ws_per_message_deflate=False,
        timeout_graceful_shutdown=1,
    )
    return uvicorn.Server(config)


def _abort_connections(server) -> None:
    """Cắt ngang các kết nối còn lại (client không chịu đọc hay đóng)."""
    for connection in list(server.server_state.connections):
        connection.transport.abort()


def _stop_server(server, thread: threading.Thread, loops: list) -> None:
    """Dừng êm; quá 0,8 giây còn kết nối thì cắt ngang."""
    server.should_exit = True
    thread.join(0.8)
    if thread.is_alive():
        try:
            loops[0].call_soon_threadsafe(_abort_connections, server)
        except RuntimeError:
            pass  # vòng lặp vừa đóng xong
        thread.join(1.0)


def _start_and_wait(server, thread: threading.Thread, sock: socket.socket) -> None:
    """Chạy luồng và đợi tới khi server nhận kết nối được."""
    thread.start()
    while not server.started:
        if not thread.is_alive():
            sock.close()
            raise OSError("Không khởi động được máy chủ WebSocket")
        time.sleep(0.01)


def start_asgi_in_background(
    app, host: str = "127.0.0.1", port: int = 0
) -> tuple[Callable[[], None], int]:
    """Chạy ứng dụng ASGI bằng uvicorn trong luồng nền."""
    server = _make_server(app)
    sock = bind_socket(host, port)
    real_port = sock.getsockname()[1]
    loops: list[asyncio.AbstractEventLoop] = []

    async def serve() -> None:
        loops.append(asyncio.get_running_loop())
        await server.serve(sockets=[sock])

    thread = threading.Thread(
        target=lambda: asyncio.run(serve()), name="asgi-server", daemon=True
    )

    def stop() -> None:
        _stop_server(server, thread, loops)
        sock.close()

    _start_and_wait(server, thread, sock)
    return stop, real_port


@contextmanager
def ws_errors() -> Iterator[None]:
    """Đổi lỗi của thư viện websockets thành ``ConnectionError`` (một OSError)."""
    try:
        yield
    except WebSocketException as exc:
        raise ConnectionError(f"Lỗi kết nối WebSocket: {exc}") from exc


def open_websocket(host: str, port: int, path: str) -> ClientConnection:
    """Kết nối tới server, tắt nén và không đi qua proxy."""
    options = {"compression": None, "open_timeout": 5, "close_timeout": 1}
    # Bản websockets mới tự dùng proxy của hệ thống; bản cũ không có tham số này.
    if "proxy" in inspect.signature(connect).parameters:
        options["proxy"] = None
    with ws_errors():
        return connect(f"ws://{host}:{port}{path}", **options)


def run_echo_loop(echo: Callable[[str], str]) -> None:
    """Gửi từng dòng stdin, in phản hồi kèm thời gian khứ hồi (ms)."""
    for line in sys.stdin:
        text = line.rstrip("\r\n")
        start = time.perf_counter()
        reply = echo(text)
        elapsed = (time.perf_counter() - start) * 1000
        print(f"{reply}  ({elapsed:.2f} ms)", flush=True)


def run_text_client(host: str, port: int, path: str) -> None:
    """Client echo cho server WebSocket thuần (không có giao thức bên trên)."""
    with open_websocket(host, port, path) as websocket, ws_errors():

        def echo(text: str) -> str:
            websocket.send(text)
            return websocket.recv(timeout=REPLY_TIMEOUT)

        run_echo_loop(echo)


async def wait_closed(server, timeout: float) -> None:
    """Đóng server asyncio, không chờ quá ``timeout`` giây."""
    server.close()
    try:
        await asyncio.wait_for(server.wait_closed(), timeout)
    except asyncio.TimeoutError:  # noqa: UP041 - Python 3.10 cần đúng tên này
        pass  # asyncio.run sẽ huỷ các tác vụ còn lại
