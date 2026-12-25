"""Server chat TCP: mỗi kết nối một luồng (thread-per-connection).

Nguyên lý: luồng chính chỉ ``accept``; mỗi client có một luồng riêng gọi
``recv`` kiểu chặn. Hệ điều hành lo việc chuyển qua lại giữa các luồng.

Ưu điểm: mã tuần tự, dễ hiểu; việc nhận từ mỗi client độc lập với nhau.
Nhược điểm: mỗi luồng tốn bộ nhớ ngăn xếp và chi phí chuyển ngữ cảnh nên khó
lên tới hàng nghìn kết nối; phải đồng bộ dữ liệu chung bằng khoá.

Đồng bộ: khoá phòng bảo vệ ``ChatRoom`` và danh sách client; khoá gửi riêng
từng client giữ cho hai luồng không xen byte vào nhau. Khoá phòng được nhả
trước khi gửi để việc vào, rời, đổi tên không phải chờ I/O mạng, nhưng các luồng
phát tin vẫn kẹt ở client chậm cho tới khi nó bị gỡ.

Đánh đổi quan trọng: luồng phát tin gửi lần lượt cho từng người nhận, nên khi
tới một client không chịu đọc (bộ đệm TCP đã đầy) nó kẹt ở ``sendall``, các
luồng phát tin khác cũng kẹt ở khoá gửi của client đó. Người đứng sau trong
danh sách phải chờ tới khi client chậm bị gỡ (tối đa khoảng ``SEND_TIMEOUT``
= 5 giây). Hướng khắc phục: mỗi client có một hàng đợi gửi có giới hạn và một
luồng ghi riêng, luồng phát tin chỉ việc bỏ tin vào hàng đợi. Ngoài ra, vì
không giữ khoá phòng khi gửi, hai tin phát gần nhau có thể đến các người nhận
theo thứ tự khác nhau.
"""

import itertools
import logging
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
    shutdown_quietly,
)

logger = logging.getLogger("demos")

SEND_TIMEOUT = 5.0


class _Client:
    def __init__(self, client_id: int, conn: socket.socket) -> None:
        self.id = client_id
        self.conn = conn
        self.send_lock = threading.Lock()

    def send(self, data: bytes) -> None:
        """Gửi trọn dữ liệu; lỗi hoặc quá hạn thì ngắt để luồng nhận dọn dẹp."""
        with self.send_lock:
            try:
                self.conn.sendall(data)
            except OSError as error:
                logger.info("Gỡ client %d: %s", self.id, error)
                shutdown_quietly(self.conn)


class _ThreadingChatServer:
    def __init__(self, host: str, port: int, echo: bool) -> None:
        self.listener = open_listener(host, port)
        self.listener.settimeout(0.2)
        self.echo = echo
        self.room = ChatRoom()
        self.lock = threading.Lock()
        self.clients: dict[int, _Client] = {}
        self.threads: list[threading.Thread] = []
        self.stopping = threading.Event()
        self.acceptor = threading.Thread(target=self.accept_loop, daemon=True)

    def accept_loop(self) -> None:
        """Nhận kết nối và giao cho một luồng mới."""
        ids = itertools.count(1)
        while not self.stopping.is_set():
            try:
                conn, _ = self.listener.accept()
                conn.settimeout(SEND_TIMEOUT)
                enable_nodelay(conn)
            except TimeoutError:
                continue
            except OSError as error:
                logger.warning("accept lỗi: %s", error)
                self.stopping.wait(0.1)
                continue
            client = _Client(next(ids), conn)
            thread = threading.Thread(target=self.serve, args=(client,), daemon=True)
            with self.lock:
                self.clients[client.id] = client
                self.threads = [t for t in self.threads if t.is_alive()]
                self.threads.append(thread)
            thread.start()

    def serve(self, client: _Client) -> None:
        """Toàn bộ vòng đời một client, chạy trên luồng của nó."""
        logger.info("Client %d kết nối", client.id)
        try:
            if not self.echo:
                with self.lock:
                    outgoing = self.room.join(client.id)
                self.dispatch(outgoing)
            self.read_lines(client)
        except LineTooLongError as error:
            logger.info("Ngắt client %d: %s", client.id, error)
        except OSError as error:
            logger.info("Client %d mất kết nối: %s", client.id, error)
        finally:
            self.remove(client)

    def read_lines(self, client: _Client) -> None:
        """Nhận và xử lý từng dòng cho tới khi client đóng hoặc ``/quit``."""
        decoder = LineDecoder()
        while not self.stopping.is_set():
            try:
                data = client.conn.recv(4096)
            except TimeoutError:
                continue
            if not data:
                return
            for raw in iter_lines(decoder, data):
                if self.echo:
                    client.send(raw + b"\n")
                    continue
                with self.lock:
                    outgoing = self.room.handle_line(client.id, decode_line(raw))
                    has_left = client.id not in self.room
                self.dispatch(outgoing)
                if has_left:
                    return

    def dispatch(self, outgoing: Outgoing) -> None:
        """Gửi các dòng tới đúng người nhận, không giữ khoá phòng khi gửi."""
        for client_id, line in outgoing:
            with self.lock:
                target = self.clients.get(client_id)
            if target is not None and not self.stopping.is_set():
                target.send(f"{line}\n".encode())

    def remove(self, client: _Client) -> None:
        """Gỡ client, báo cho cả phòng rồi đóng socket."""
        with self.lock:
            self.clients.pop(client.id, None)
            outgoing = self.room.leave(client.id)
        self.dispatch(outgoing)
        shutdown_quietly(client.conn)
        with client.send_lock:
            client.conn.close()
        logger.info("Client %d đã đóng", client.id)

    def stop(self) -> None:
        """Dừng nhận, đánh thức mọi luồng rồi chờ chúng kết thúc."""
        self.stopping.set()
        self.acceptor.join(1.0)
        self.listener.close()
        with self.lock:
            clients = list(self.clients.values())
            threads = list(self.threads)
        for client in clients:
            shutdown_quietly(client.conn)
        deadline = time.monotonic() + 1.0
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))
        # Phòng khi shutdown không đánh thức được recv: đóng hẳn socket.
        if any(thread.is_alive() for thread in threads):
            for client in clients:
                client.conn.close()
            for thread in threads:
                thread.join(0.1)


def start_server_in_background(
    host: str = "127.0.0.1", port: int = 0, *, echo: bool = False, **opts
) -> tuple[Callable[[], None], int]:
    """Chạy server ở luồng nền, trả ``(stop_fn, cổng thật)``."""
    server = _ThreadingChatServer(host, port, echo)
    actual_port = server.listener.getsockname()[1]
    server.acceptor.start()
    return server.stop, actual_port
