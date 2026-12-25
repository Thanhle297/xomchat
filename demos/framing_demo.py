"""Minh hoạ vì sao TCP cần đóng khung thông điệp.

TCP chỉ bảo đảm byte tới đủ và đúng thứ tự, không giữ ranh giới giữa các lần
``send``. Demo chạy trên kết nối TCP thật qua loopback và cho thấy: (1) nhiều
lần gửi dính thành một lần nhận; (2) một thông điệp vỡ thành nhiều lần nhận,
cắt đôi cả ký tự tiếng Việt; (3) cả hai được giải quyết bằng đóng khung theo
dòng hoặc theo tiền tố độ dài.

Để kết quả giống nhau mỗi lần chạy, bên nhận chờ dữ liệu tới đủ (``MSG_PEEK``)
hoặc đọc xong mảnh này bên gửi mới gửi mảnh sau.
"""

import select
import socket
import struct
from collections.abc import Iterator
from contextlib import contextmanager

from demos.common import (
    LineDecoder,
    enable_nodelay,
    open_listener,
    recv_exact,
    recv_frame,
    send_frame,
)

MESSAGES = ["Xin chào", "Bạn khoẻ không?", "Hẹn gặp lại"]
LONG_MESSAGE = "Chiều nay cả xóm họp ở nhà văn hoá"


@contextmanager
def _tcp_pair() -> Iterator[tuple[socket.socket, socket.socket]]:
    """Một kết nối TCP loopback: (bên gửi, bên nhận)."""
    with open_listener("127.0.0.1", 0) as listener:
        with socket.create_connection(listener.getsockname(), timeout=5.0) as sender:
            receiver, _ = listener.accept()
            with receiver:
                receiver.settimeout(5.0)
                enable_nodelay(sender)
                yield sender, receiver


def _wait_for(sock: socket.socket, size: int) -> None:
    """Chờ tới khi có đủ ``size`` byte trong bộ đệm nhận (chưa lấy ra)."""
    while len(sock.recv(size, socket.MSG_PEEK)) < size:
        select.select([sock], [], [], 0.01)


def _pieces(data: bytes) -> list[bytes]:
    """Cắt thành 3 mảnh, mảnh đầu dừng giữa một ký tự nhiều byte."""
    first = next(i for i, byte in enumerate(data) if byte >= 0x80) + 1
    middle = (first + len(data)) // 2
    return [data[:first], data[first:middle], data[middle:]]


def _show_glued() -> None:
    print("1. Gửi 3 lần, bên nhận gọi recv một lần")
    with _tcp_pair() as (sender, receiver):
        for message in MESSAGES:
            sender.sendall(message.encode())
        total = sum(len(message.encode()) for message in MESSAGES)
        _wait_for(receiver, total)
        print(f"   recv -> {receiver.recv(4096).decode()!r}")
    print("   Ba thông điệp dính liền, không biết cắt ở đâu.")


def _show_split() -> None:
    print("2. Một thông điệp tới làm nhiều mảnh")
    with _tcp_pair() as (sender, receiver):
        for number, piece in enumerate(_pieces(LONG_MESSAGE.encode()), 1):
            sender.sendall(piece)
            data = recv_exact(receiver, len(piece))
            print(f"   recv {number} -> {data.decode(errors='replace')!r}")
    print("   Giải mã từng mảnh làm hỏng ký tự bị cắt đôi.")


def _show_line_framing() -> None:
    print("3. Đóng khung theo dòng (kết thúc bằng \\n)")
    stream = "".join(f"{m}\n" for m in [*MESSAGES, LONG_MESSAGE]).encode()
    with _tcp_pair() as (sender, receiver):
        decoder = LineDecoder()
        for piece in _pieces(stream):
            sender.sendall(piece)
            for line in decoder.feed(recv_exact(receiver, len(piece))):
                print(f"   thông điệp -> {line.decode()!r}")


def _show_length_framing() -> None:
    print("4. Đóng khung theo tiền tố độ dài 4 byte")
    with _tcp_pair() as (sender, receiver):
        for message in MESSAGES:
            send_frame(sender, message.encode())
        # Khung cuối gửi làm nhiều mảnh; recv_frame tự ghép lại.
        payload = LONG_MESSAGE.encode()
        for piece in _pieces(struct.pack("!I", len(payload)) + payload):
            sender.sendall(piece)
        for _ in range(len(MESSAGES) + 1):
            print(f"   thông điệp -> {recv_frame(receiver).decode()!r}")


def run_demo() -> None:
    """Chạy lần lượt bốn phần của demo và in kết quả."""
    _show_glued()
    _show_split()
    _show_line_framing()
    _show_length_framing()
