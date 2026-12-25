"""Echo WebSocket bằng thư viện ``websockets`` (đường dẫn ``/``).

Nguyên lý: mỗi kết nối là một coroutine trên vòng lặp asyncio; thư viện lo bắt
tay và đóng khung, mã ứng dụng chỉ nhận thông điệp rồi gửi trả.

Ưu điểm: gọn, sát giao thức WebSocket, ít tầng trung gian.
Nhược điểm: chỉ làm WebSocket; muốn có REST, định tuyến thì phải tự ghép thêm.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable

import websockets

from demos.ws_common import BACKLOG, bind_socket, run_text_client, wait_closed

log = logging.getLogger("demos")
# Thư viện chỉ được ghi cảnh báo; sự kiện của demo đi qua logger "demos".
library_log = logging.getLogger("demos.websockets")
library_log.setLevel(logging.WARNING)


async def echo(websocket) -> None:
    """Trả lại mọi thông điệp cho đúng người gửi."""
    request = getattr(websocket, "request", None)  # bản cũ dùng websocket.path
    path = request.path if request else getattr(websocket, "path", "/")
    if path != "/":
        await websocket.close(1008, "Sai đường dẫn")
        return
    log.info("ws-websockets: có client mới")
    try:
        async for message in websocket:
            await websocket.send(message)
    except websockets.ConnectionClosed:
        pass  # client ngắt đột ngột


async def _serve(sock, ready: threading.Event, control: list) -> None:
    stop_event = asyncio.Event()
    server = await websockets.serve(
        echo,
        sock=sock,
        backlog=BACKLOG,  # không truyền thì asyncio hạ lại còn 100
        compression=None,
        close_timeout=0.5,
        logger=library_log,
    )
    control.extend([asyncio.get_running_loop(), stop_event])
    ready.set()
    await stop_event.wait()
    await wait_closed(server, 1.0)


def start_server_in_background(
    host: str = "127.0.0.1", port: int = 0
) -> tuple[Callable[[], None], int]:
    """Chạy server trong luồng nền, trả ``(stop_fn, cổng thật)``."""
    sock = bind_socket(host, port)
    real_port = sock.getsockname()[1]
    ready, control = threading.Event(), []
    thread = threading.Thread(
        target=lambda: asyncio.run(_serve(sock, ready, control)),
        name="ws-server",
        daemon=True,
    )
    thread.start()
    if not ready.wait(5):
        sock.close()
        raise OSError("Không khởi động được máy chủ WebSocket")
    return _stopper(thread, control, sock), real_port


def _stopper(thread: threading.Thread, control: list, sock) -> Callable[[], None]:
    """Tạo ``stop_fn``: báo vòng lặp dừng rồi chờ luồng kết thúc."""
    lock = threading.Lock()

    def stop() -> None:
        with lock:
            if control:
                loop, stop_event = control
                control.clear()
                loop.call_soon_threadsafe(stop_event.set)
        thread.join(1.8)
        sock.close()

    return stop


def run_client(host: str, port: int) -> None:
    """Gửi từng dòng stdin tới server và in phản hồi."""
    run_text_client(host, port, "/")
