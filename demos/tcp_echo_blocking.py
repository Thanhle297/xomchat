"""Echo TCP kiểu chặn (blocking), phục vụ lần lượt từng client.

Nguyên lý: đi đúng vòng đời ``socket -> bind -> listen -> accept -> recv ->
send -> close``. Mỗi lời gọi ``accept``/``recv``/``send`` đứng chờ cho tới khi
có việc. Chương trình chỉ có một đường thực thi nên trong lúc đang trò chuyện
với client thứ nhất, client thứ hai phải nằm chờ trong hàng đợi ``listen``.

Ưu điểm: mã ngắn, đọc từ trên xuống, không phải đồng bộ hoá.
Nhược điểm: không phục vụ đồng thời; một client im lặng làm mọi người khác chờ.

Ghi chú: ``send`` có thể chỉ gửi được một phần dữ liệu, vì vậy dùng
``sendall``. Thời gian chờ ngắn trên ``accept`` và ``recv`` chỉ để dừng được
server, không làm thay đổi mô hình chặn.
"""

import logging
import socket
import threading
from collections.abc import Callable

from demos.chat_client import run_session
from demos.common import enable_nodelay, open_listener, shutdown_quietly

logger = logging.getLogger("demos")


class _EchoServer:
    def __init__(self, host: str, port: int) -> None:
        self.listener = open_listener(host, port)
        self.listener.settimeout(0.2)
        self.conn: socket.socket | None = None
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.serve, daemon=True)

    def serve(self) -> None:
        """Vòng lặp chính: nhận một kết nối, phục vụ xong mới nhận tiếp."""
        while not self.stopping.is_set():
            try:
                conn, address = self.listener.accept()
            except TimeoutError:
                continue
            except OSError as error:
                logger.warning("accept lỗi: %s", error)
                self.stopping.wait(0.1)
                continue
            logger.info("Kết nối từ %s:%s", *address[:2])
            with conn:
                self.conn = conn
                self.echo(conn)
                self.conn = None
            logger.info("Đóng kết nối %s:%s", *address[:2])

    def echo(self, conn: socket.socket) -> None:
        """Nhận gì gửi lại nấy cho tới khi client đóng."""
        try:
            conn.settimeout(5.0)
            enable_nodelay(conn)
            while not self.stopping.is_set():
                try:
                    data = conn.recv(4096)
                except TimeoutError:
                    continue
                if not data:
                    return
                conn.sendall(data)
        except OSError as error:
            logger.info("Mất kết nối: %s", error)

    def stop(self) -> None:
        """Dừng server; gọi nhiều lần vẫn an toàn."""
        self.stopping.set()
        conn = self.conn
        if conn is not None:
            shutdown_quietly(conn)
        self.thread.join(1.0)
        if self.thread.is_alive() and conn is not None:
            conn.close()
            self.thread.join(0.5)
        self.listener.close()


def start_server_in_background(
    host: str = "127.0.0.1", port: int = 0, **opts
) -> tuple[Callable[[], None], int]:
    """Chạy server ở luồng nền, trả ``(stop_fn, cổng thật)``."""
    server = _EchoServer(host, port)
    actual_port = server.listener.getsockname()[1]
    server.thread.start()
    return server.stop, actual_port


def run_client(host: str, port: int, **opts) -> None:
    """Gửi từng dòng của stdin và in phản hồi."""
    with socket.create_connection((host, port), timeout=5.0) as sock:
        run_session(sock)
