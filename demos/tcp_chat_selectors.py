"""Server chat TCP: một luồng, socket không chặn, ghép kênh bằng ``selectors``.

Nguyên lý: mọi socket đặt non-blocking; ``DefaultSelector`` (epoll trên Linux,
kqueue trên BSD/macOS, ``select`` trên Windows) báo socket nào đọc hoặc ghi
được. ``send`` có thể chỉ gửi được một phần nên mỗi kết nối có bộ đệm ghi, và
``EVENT_WRITE`` chỉ được đăng ký khi bộ đệm còn dữ liệu (nếu không, vòng lặp sẽ
thức dậy liên tục). Đệm quá 1 MiB nghĩa là client không chịu đọc: gỡ nó.

Ưu điểm: một luồng phục vụ rất nhiều kết nối, tốn ít bộ nhớ, không cần khoá.
Nhược điểm: phải tự quản lý trạng thái và bộ đệm của từng kết nối; một việc xử
lý lâu làm đứng mọi người; trên Windows ``select`` giới hạn khoảng 512 socket.

Đóng êm: khi client gửi ``/quit``, đóng chiều ghi (EOF) hoặc gửi dòng quá dài,
server ngừng đọc, cho rời phòng ngay, gửi nốt bộ đệm (tối đa 5 giây) rồi đóng.
Khi ``accept`` lỗi (vd. hết file descriptor) thì tạm ngừng nhận 0,5 giây, nếu
không socket nghe cứ báo "đọc được" và vòng lặp quay liên tục.
"""

import itertools
import logging
import selectors
import socket
import threading
import time
from collections.abc import Callable

from demos.chat_room import ChatRoom, Outgoing
from demos.common import (
    LineDecoder,
    LineTooLongError,
    decode_line,
    enable_nodelay,
    iter_lines,
    open_listener,
)

logger = logging.getLogger("demos")

MAX_BUFFER = 1024 * 1024
_READ = selectors.EVENT_READ
_WRITE = selectors.EVENT_WRITE


class _Connection:
    def __init__(self, client_id: int, sock: socket.socket) -> None:
        self.id = client_id
        self.sock = sock
        self.decoder = LineDecoder()
        self.outbox = bytearray()
        self.close_at: float | None = None  # hạn đóng khi đang gửi nốt
        self.dead = False


class _SelectorsChatServer:
    def __init__(self, host: str, port: int, echo: bool) -> None:
        self.listener = open_listener(host, port)
        self.listener.setblocking(False)
        self.selector = selectors.DefaultSelector()
        self.selector.register(self.listener, _READ)
        self.echo = echo
        self.room = ChatRoom()
        self.connections: dict[int, _Connection] = {}
        self.doomed: list[_Connection] = []
        self.ids = itertools.count(1)
        self.accept_at: float | None = None  # lúc nhận lại sau khi lỗi
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self) -> None:
        """Vòng lặp sự kiện duy nhất của server."""
        try:
            while not self.stopping.is_set():
                for key, events in self.wait(0.2):
                    if key.data is None:
                        self.accept()
                    else:
                        self.service(key.data, events)
                    self.reap()
                self.expire()
                self.resume_accept()
        finally:
            self.close_all()

    def wait(self, timeout: float) -> list:
        # select() trên Windows báo lỗi nếu không có socket nào để theo dõi.
        if not self.selector.get_map():
            self.stopping.wait(timeout)
            return []
        return self.selector.select(timeout)

    def resume_accept(self) -> None:
        if self.accept_at is not None and time.monotonic() >= self.accept_at:
            self.selector.register(self.listener, _READ)
            self.accept_at = None

    def accept(self) -> None:
        try:
            sock, _ = self.listener.accept()
            sock.setblocking(False)
            enable_nodelay(sock)
        except BlockingIOError:
            return
        except OSError as error:
            logger.warning("accept lỗi: %s", error)
            self.selector.unregister(self.listener)
            self.accept_at = time.monotonic() + 0.5
            return
        conn = _Connection(next(self.ids), sock)
        self.connections[conn.id] = conn
        self.selector.register(sock, _READ, conn)
        logger.info("Client %d kết nối", conn.id)
        if not self.echo:
            self.dispatch(self.room.join(conn.id))

    def service(self, conn: _Connection, events: int) -> None:
        """Xử lý sự kiện đọc/ghi của một kết nối."""
        if events & _WRITE and not conn.dead:
            self.flush(conn)
        if not events & _READ or conn.dead or conn.close_at is not None:
            return
        try:
            data = conn.sock.recv(4096)
        except BlockingIOError:
            return
        except OSError:
            self.kill(conn)
            return
        if not data:  # client đóng chiều ghi, có thể vẫn đang chờ nhận
            self.finish(conn)
            return
        try:
            for raw in iter_lines(conn.decoder, data):
                self.handle(conn, raw)
        except LineTooLongError as error:
            logger.info("Ngắt client %d: %s", conn.id, error)
            self.finish(conn)

    def handle(self, conn: _Connection, raw: bytes) -> None:
        """Xử lý một dòng đã nhận đủ."""
        if conn.dead or conn.close_at is not None:
            return
        if self.echo:
            self.send(conn, raw + b"\n")
            return
        self.dispatch(self.room.handle_line(conn.id, decode_line(raw)))
        if conn.id not in self.room:  # đã /quit
            self.finish(conn)

    def finish(self, conn: _Connection) -> None:
        """Ngừng đọc, rời phòng ngay, đóng sau khi gửi hết bộ đệm."""
        if conn.dead or conn.close_at is not None:
            return
        conn.close_at = time.monotonic() + 5.0
        self.dispatch(self.room.leave(conn.id))
        self.flush(conn)

    def dispatch(self, outgoing: Outgoing) -> None:
        for client_id, line in outgoing:
            conn = self.connections.get(client_id)
            if conn is not None:
                self.send(conn, f"{line}\n".encode())

    def send(self, conn: _Connection, data: bytes) -> None:
        """Xếp dữ liệu vào bộ đệm ghi rồi thử gửi ngay."""
        if conn.dead:
            return
        conn.outbox += data
        self.flush(conn)
        if len(conn.outbox) > MAX_BUFFER:
            logger.info("Gỡ client %d: không chịu đọc", conn.id)
            self.kill(conn)

    def flush(self, conn: _Connection) -> None:
        """Gửi phần gửi được, đăng ký chờ ghi nếu còn dư."""
        try:
            if conn.outbox:
                del conn.outbox[: conn.sock.send(conn.outbox)]
        except BlockingIOError:
            pass
        except OSError:
            self.kill(conn)
            return
        if conn.close_at is None:
            events = _READ | _WRITE if conn.outbox else _READ
        elif conn.outbox:
            events = _WRITE
        else:
            self.kill(conn)
            return
        if self.selector.get_key(conn.sock).events != events:
            self.selector.modify(conn.sock, events, conn)

    def kill(self, conn: _Connection) -> None:
        """Đánh dấu để gỡ sau, tránh gỡ đệ quy khi đang phát tin."""
        if not conn.dead:
            conn.dead = True
            self.doomed.append(conn)

    def reap(self) -> None:
        while self.doomed:
            conn = self.doomed.pop()
            del self.connections[conn.id]
            self.selector.unregister(conn.sock)
            conn.sock.close()
            logger.info("Client %d đã đóng", conn.id)
            self.dispatch(self.room.leave(conn.id))

    def expire(self) -> None:
        """Đóng hẳn các kết nối quá hạn mà vẫn chưa nhận hết dữ liệu."""
        now = time.monotonic()
        for conn in self.connections.values():
            if conn.close_at is not None and now > conn.close_at:
                self.kill(conn)
        self.reap()

    def close_all(self) -> None:
        for conn in self.connections.values():
            conn.sock.close()
        self.connections.clear()
        self.selector.close()
        self.listener.close()

    def stop(self) -> None:
        """Dừng vòng lặp; gọi nhiều lần vẫn an toàn."""
        self.stopping.set()
        self.thread.join(1.5)


def start_server_in_background(
    host: str = "127.0.0.1", port: int = 0, *, echo: bool = False, **opts
) -> tuple[Callable[[], None], int]:
    """Chạy server ở luồng nền, trả ``(stop_fn, cổng thật)``."""
    server = _SelectorsChatServer(host, port, echo)
    actual_port = server.listener.getsockname()[1]
    server.thread.start()
    return server.stop, actual_port
