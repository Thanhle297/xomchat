"""Echo bằng Socket.IO (``python-socketio``, sự kiện ``echo``).

Socket.IO KHÔNG phải WebSocket thuần mà là một lớp giao thức nằm TRÊN WebSocket:

* Engine.IO v4 (tầng vận chuyển): ``0{...}`` mở phiên, ``2`` ping, ``3`` pong,
  ``4`` mang một gói của tầng trên.
* Socket.IO v5: ``0`` kết nối vào namespace, ``2`` sự kiện. Ghép lại: ``40`` xin
  kết nối, ``42["echo","..."]`` phát sự kiện.

Vì vậy client WebSocket thường không nói chuyện được với server Socket.IO. Client
ở đây tự cài đặt đúng phần tối thiểu của hai giao thức trên để thấy rõ điều đó.

Ưu điểm: có sự kiện đặt tên, phòng, xác nhận, tự kết nối lại (ở client chính
thức), dự phòng HTTP long-polling.
Nhược điểm: thêm byte và xử lý cho mỗi thông điệp; hai đầu phải cùng dùng
Socket.IO.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import socketio

from demos import ws_common

log = logging.getLogger("demos")
# Đưa logger riêng ở mức WARNING để thư viện không tự gắn handler và in log.
library_log = logging.getLogger("demos.socketio")
library_log.setLevel(logging.WARNING)

PATH = "/socket.io/?EIO=4&transport=websocket"
# Nhịp ping của server (giây), trùng mặc định của thư viện.
PING_INTERVAL = 25.0
PING_TIMEOUT = 20.0


def create_app() -> socketio.ASGIApp:
    """Tạo server Socket.IO dạng ứng dụng ASGI."""
    server = socketio.AsyncServer(
        async_mode="asgi",
        transports=["websocket"],
        ping_interval=PING_INTERVAL,
        ping_timeout=PING_TIMEOUT,
        logger=library_log,
        engineio_logger=library_log,
    )

    @server.event
    async def connect(sid, environ):
        log.info("ws-socketio: có client mới")

    @server.event
    async def echo(sid, data):
        await server.emit("echo", data, to=sid)

    return socketio.ASGIApp(server)


def start_server_in_background(
    host: str = "127.0.0.1", port: int = 0
) -> tuple[Callable[[], None], int]:
    """Chạy server trong luồng nền, trả ``(stop_fn, cổng thật)``."""
    return ws_common.start_asgi_in_background(create_app(), host, port)


class SocketIOClient:
    """Client Socket.IO tối giản trên một kết nối WebSocket.

    Luồng đọc riêng để trả lời ping ngay cả khi chương trình đang chờ bàn phím;
    nếu không, server sẽ coi client đã chết và ngắt.
    """

    def __init__(self, websocket) -> None:
        self.websocket = websocket
        self.pongs = 0
        self.replies: queue.Queue[str | None] = queue.Queue()

    def handshake(self) -> None:
        """Nhận gói mở phiên ``0{...}``, gửi ``40``, chờ ``40{...}``."""
        timeout = ws_common.REPLY_TIMEOUT
        if not self.websocket.recv(timeout=timeout).startswith("0"):
            raise ConnectionError("Server không nói giao thức Engine.IO")
        self.websocket.send("40")
        while not (packet := self.websocket.recv(timeout=timeout)).startswith("40"):
            if packet != "2":
                raise ConnectionError(f"Server Socket.IO từ chối: {packet}")
            self.websocket.send("3")

    def read_loop(self) -> None:
        """Đọc mọi gói: ping thì trả pong, sự kiện ``echo`` thì xếp hàng."""
        try:
            for packet in self.websocket:
                if packet == "2":
                    self.websocket.send("3")
                    self.pongs += 1
                elif packet.startswith("42"):
                    name, *args = json.loads(packet[2:])
                    if name == "echo":
                        self.replies.put(args[0])
                elif packet.startswith(("1", "41")):
                    break  # server đóng phiên
        except (ws_common.WebSocketException, OSError):
            pass  # mất kết nối: báo qua None bên dưới
        finally:
            self.replies.put(None)

    def echo(self, text: str) -> str:
        """Phát sự kiện ``echo`` và chờ server phát lại."""
        with ws_common.ws_errors():
            self.websocket.send("42" + json.dumps(["echo", text], ensure_ascii=False))
        try:
            reply = self.replies.get(timeout=ws_common.REPLY_TIMEOUT)
        except queue.Empty:
            raise TimeoutError("Server không trả lời") from None
        if reply is None:
            raise ConnectionError("Server đã đóng kết nối")
        return reply


@contextmanager
def open_client(host: str, port: int) -> Iterator[SocketIOClient]:
    """Kết nối, bắt tay và chạy luồng đọc."""
    with ws_common.open_websocket(host, port, PATH) as websocket:
        client = SocketIOClient(websocket)
        with ws_common.ws_errors():
            client.handshake()
        reader = threading.Thread(target=client.read_loop, daemon=True)
        reader.start()
        try:
            yield client
        finally:
            websocket.close()
            reader.join(1)


def run_client(host: str, port: int) -> None:
    """Gửi từng dòng stdin tới server và in phản hồi."""
    with open_client(host, port) as client:
        ws_common.run_echo_loop(client.echo)
