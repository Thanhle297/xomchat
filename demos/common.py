"""Phần dùng chung cho các demo TCP: đóng khung thông điệp và mở socket nghe.

TCP là một dòng byte liên tục, không giữ ranh giới thông điệp: nhiều lần gửi có
thể dính thành một lần nhận, một lần gửi có thể vỡ thành nhiều lần nhận. Ứng
dụng phải tự đánh dấu ranh giới, thường theo một trong hai cách:

* Theo dòng: mỗi thông điệp kết thúc bằng ``\\n``. Dễ đọc, gõ được bằng tay,
  nhưng nội dung không được chứa ``\\n`` và phải dò từng byte.
* Theo tiền tố độ dài: 4 byte ghi độ dài rồi tới nội dung. Chở được dữ liệu
  nhị phân bất kỳ, nhưng khó gõ tay và một độ dài sai làm lệch cả dòng byte.

Cả hai cách đều phải giới hạn độ dài để một bên xấu không làm cạn bộ nhớ.
"""

import os
import socket
import struct
from collections.abc import Iterator

MAX_LINE = 4096
MAX_FRAME = 1024 * 1024
BACKLOG = 512
_HEADER = struct.Struct("!I")


class LineTooLongError(ValueError):
    """Một dòng dài quá giới hạn; ``lines`` là các dòng hợp lệ đứng trước nó."""

    def __init__(self, message: str, lines: list[bytes]) -> None:
        super().__init__(message)
        self.lines = lines


class LineDecoder:
    """Gom các mảnh byte nhận được và tách thành từng dòng."""

    def __init__(self, max_len: int = MAX_LINE) -> None:
        self.max_len = max_len
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[bytes]:
        """Nạp thêm dữ liệu, trả các dòng đã đủ (bỏ ``\\n``, còn giữ ``\\r``)."""
        self._buffer += data
        *lines, rest = bytes(self._buffer).split(b"\n")
        for index, line in enumerate([*lines, rest]):
            # Ký tự \r cuối dòng không tính vào độ dài.
            if len(line.removesuffix(b"\r")) > self.max_len:
                message = f"dòng dài quá {self.max_len} byte"
                raise LineTooLongError(message, lines[:index])
        self._buffer = bytearray(rest)
        return lines


def iter_lines(decoder: LineDecoder, data: bytes) -> Iterator[bytes]:
    """Như ``feed``, nhưng đưa ra các dòng hợp lệ trước rồi mới báo quá dài."""
    try:
        yield from decoder.feed(data)
    except LineTooLongError as error:
        yield from error.lines
        raise


def decode_line(raw: bytes) -> str:
    """Đổi một dòng byte thành chuỗi an toàn để hiển thị.

    Bỏ ``\\r`` cuối, thay byte không phải UTF-8 bằng ký tự thay thế.
    Đổi tab và dấu cách không ngắt thành dấu cách thường, rồi loại các ký tự
    không in được: mã điều khiển (vd. ESC dùng để điều khiển terminal), ký tự
    đổi chiều chữ. Giữ lại ZWJ (U+200D) vì emoji ghép cần nó.
    """
    text = raw.removesuffix(b"\r").decode("utf-8", errors="replace")
    text = text.translate({ord("\t"): " ", 0xA0: " "})
    return "".join(char for char in text if char.isprintable() or char == "\u200d")


def recv_exact(sock: socket.socket, size: int) -> bytes:
    """Nhận đúng ``size`` byte; kết nối đóng giữa chừng thì ném lỗi."""
    buffer = bytearray()
    while len(buffer) < size:
        chunk = sock.recv(size - len(buffer))
        if not chunk:
            raise ConnectionError(f"kết nối đóng khi mới nhận {len(buffer)}/{size}")
        buffer += chunk
    return bytes(buffer)


def send_frame(sock: socket.socket, payload: bytes) -> None:
    """Gửi một khung: 4 byte độ dài (big-endian) rồi tới nội dung."""
    if len(payload) > MAX_FRAME:
        raise ValueError("khung lớn quá 1 MiB")
    sock.sendall(_HEADER.pack(len(payload)) + payload)


def recv_frame(sock: socket.socket) -> bytes:
    """Nhận trọn một khung do ``send_frame`` gửi."""
    (size,) = _HEADER.unpack(recv_exact(sock, _HEADER.size))
    if size > MAX_FRAME:
        raise ValueError("khung lớn quá 1 MiB")
    return recv_exact(sock, size)


def enable_nodelay(sock: socket.socket) -> None:
    """Tắt thuật toán Nagle để thông điệp nhỏ được gửi đi ngay."""
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)


def open_listener(host: str, port: int) -> socket.socket:
    """Tạo socket TCP đã bind và listen; cổng bận thì ném ``OSError``."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        # Trên Windows, SO_REUSEADDR cho phép chiếm cổng đang dùng nên không bật.
        if os.name != "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sock.listen(BACKLOG)
    except OSError:
        sock.close()
        raise
    return sock


def shutdown_quietly(sock: socket.socket) -> None:
    """Đóng cả hai chiều để đánh thức luồng đang chờ; bỏ qua nếu đã đóng."""
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
