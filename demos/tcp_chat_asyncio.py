"""Server chat TCP bằng ``asyncio``: mỗi kết nối một coroutine.

Nguyên lý: vòng lặp sự kiện chạy nhiều coroutine trên một luồng; mỗi ``await``
là một điểm nhường quyền. Bên dưới, Linux/macOS mặc định dùng vòng lặp dựa trên
``selectors``; Windows mặc định dùng Proactor (IOCP), báo khi thao tác đã xong
chứ không phải khi socket sẵn sàng. Mã viết tuần tự như bản đa luồng nhưng chi
phí mỗi kết nối nhỏ như bản selectors.
``StreamWriter`` tự giữ bộ đệm ghi; đệm quá 1 MiB thì gỡ client.

Ưu điểm: dễ đọc, chịu được nhiều kết nối, không cần khoá vì chỉ chuyển việc ở
``await``.
Nhược điểm: một lời gọi chặn hoặc tính toán lâu làm đứng cả server; phải dùng
thư viện hỗ trợ async.

Lưu ý khi dừng: từ Python 3.12, ``Server.wait_closed()`` chờ mọi kết nối kết
thúc, nên phải đóng các client trước.
"""

import asyncio
import itertools
import logging
import socket
import threading
from collections.abc import Callable

from demos.chat_room import ChatRoom, Outgoing
from demos.common import (
    BACKLOG,
    LineDecoder,
    LineTooLongError,
    decode_line,
    enable_nodelay,
    iter_lines,
    open_listener,
)

logger = logging.getLogger("demos")

MAX_BUFFER = 1024 * 1024


class _AsyncioChatServer:
    def __init__(self, listener: socket.socket, echo: bool) -> None:
        self.listener = listener
        self.echo = echo
        self.room = ChatRoom()
        self.writers: dict[int, asyncio.StreamWriter] = {}
        self.tasks: set[asyncio.Task] = set()
        self.ids = itertools.count(1)
        self.loop: asyncio.AbstractEventLoop | None = None
        self.stop_event: asyncio.Event | None = None
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self) -> None:
        try:
            asyncio.run(self.main())
        finally:
            self.listener.close()
            self.ready.set()

    async def main(self) -> None:
        """Phục vụ cho tới khi được yêu cầu dừng rồi đóng mọi kết nối."""
        self.loop = asyncio.get_running_loop()
        self.stop_event = asyncio.Event()
        # backlog của start_server còn là số lần accept mỗi vòng lặp: để lớn thì
        # khi hết file descriptor asyncio in chừng ấy lỗi. Vì vậy truyền 1, rồi
        # tự đặt lại hàng đợi listen (start_server vừa gọi listen(1)).
        server = await asyncio.start_server(self.serve, sock=self.listener, backlog=1)
        self.listener.listen(BACKLOG)
        self.ready.set()
        await self.stop_event.wait()
        await self.stop_accepting()
        server.close()
        for writer in self.writers.values():
            writer.transport.abort()
        if self.tasks:
            await asyncio.wait(self.tasks, timeout=1.0)

    async def stop_accepting(self) -> None:
        """Ngừng nhận và chờ các kết nối vừa accept kịp chạy tới ``serve``.

        Đóng server ngay thì các kết nối đó gắn vào server đã đóng: asyncio in
        lỗi và bỏ rơi socket.
        """
        try:
            self.loop.remove_reader(self.listener.fileno())
        except NotImplementedError:
            pass  # Proactor tạo transport ngay khi accept, không có khoảng hở này.
        # Mỗi kết nối cần vài vòng lặp: tạo transport, connection_made, serve.
        for _ in range(5):
            await asyncio.sleep(0)

    async def serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Toàn bộ vòng đời một client."""
        client_id = next(self.ids)
        self.tasks.add(asyncio.current_task())
        self.writers[client_id] = writer
        logger.info("Client %d kết nối", client_id)
        try:
            enable_nodelay(writer.get_extra_info("socket"))
            if not self.echo:
                self.dispatch(self.room.join(client_id))
            await self.read_lines(client_id, reader, writer)
        except LineTooLongError as error:
            logger.info("Ngắt client %d: %s", client_id, error)
        except OSError as error:
            logger.info("Client %d mất kết nối: %s", client_id, error)
        finally:
            await self.remove(client_id, writer)

    async def read_lines(
        self,
        client_id: int,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Nhận và xử lý từng dòng cho tới khi client đóng hoặc ``/quit``."""
        decoder = LineDecoder()
        while data := await reader.read(4096):
            for raw in iter_lines(decoder, data):
                if self.echo:
                    self.send(writer, raw + b"\n")
                    continue
                self.dispatch(self.room.handle_line(client_id, decode_line(raw)))
                if client_id not in self.room:
                    return

    def dispatch(self, outgoing: Outgoing) -> None:
        for client_id, line in outgoing:
            writer = self.writers.get(client_id)
            if writer is not None:
                self.send(writer, f"{line}\n".encode())

    def send(self, writer: asyncio.StreamWriter, data: bytes) -> None:
        """Ghi không chờ; client để dồn quá nhiều thì bị ngắt."""
        if writer.transport.is_closing():
            return
        writer.write(data)
        if writer.transport.get_write_buffer_size() > MAX_BUFFER:
            logger.info("Gỡ một client không chịu đọc")
            writer.transport.abort()

    async def remove(self, client_id: int, writer: asyncio.StreamWriter) -> None:
        """Báo cả phòng, đóng kết nối (chờ gửi nốt tối đa 5 giây)."""
        self.dispatch(self.room.leave(client_id))
        writer.close()
        closed = asyncio.ensure_future(writer.wait_closed())
        done, _ = await asyncio.wait({closed}, timeout=5.0)
        if not done:
            writer.transport.abort()
        elif closed.exception() is not None:
            logger.debug("Lỗi khi đóng: %s", closed.exception())
        del self.writers[client_id]
        self.tasks.discard(asyncio.current_task())
        logger.info("Client %d đã đóng", client_id)

    def stop(self) -> None:
        """Yêu cầu vòng lặp dừng; gọi nhiều lần vẫn an toàn."""
        if self.thread.is_alive():
            try:
                self.loop.call_soon_threadsafe(self.stop_event.set)
            except RuntimeError:  # vòng lặp vừa đóng
                pass
            self.thread.join(1.5)


def start_server_in_background(
    host: str = "127.0.0.1", port: int = 0, *, echo: bool = False, **opts
) -> tuple[Callable[[], None], int]:
    """Chạy vòng lặp asyncio ở luồng nền, trả ``(stop_fn, cổng thật)``."""
    # Bind ngay ở đây để cổng bận báo lỗi cho người gọi.
    listener = open_listener(host, port)
    actual_port = listener.getsockname()[1]
    server = _AsyncioChatServer(listener, echo)
    server.thread.start()
    if not server.ready.wait(5.0) or not server.thread.is_alive():
        raise OSError("không khởi động được server asyncio")
    return server.stop, actual_port
