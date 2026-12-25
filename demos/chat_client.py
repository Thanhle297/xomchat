"""Client TCP dùng chung cho các server chat và demo echo.

Client phải làm hai việc cùng lúc: chờ người dùng gõ và chờ server gửi tới. Vì
``select`` trên stdin không chạy được trên Windows, client dùng một luồng riêng
để nhận, còn luồng chính đọc stdin và gửi.

Ưu điểm: đơn giản, chạy được trên mọi hệ điều hành.
Nhược điểm: luồng đang chờ stdin không ngắt được, nên khi server đóng thì người
dùng phải nhấn Enter để thoát; dòng đang gõ dở có thể bị tin đến chen ngang.

Server đóng kết nối ngoài ý muốn thì ``run_session`` ném ``ConnectionResetError``;
thoát bằng ``/quit`` hoặc hết stdin là bình thường.
"""

import socket
import sys
import threading

from demos.common import MAX_FRAME, LineDecoder, decode_line, enable_nodelay


def _receive(
    sock: socket.socket, closing: threading.Event, lost: threading.Event
) -> None:
    """In mọi dòng server gửi tới cho đến khi kết nối đóng."""
    # Dòng server gửi có thêm tên người gửi nên dài hơn giới hạn của client.
    decoder = LineDecoder(MAX_FRAME)
    try:
        while data := sock.recv(4096):
            for line in decoder.feed(data):
                print(decode_line(line), flush=True)
    except (OSError, ValueError):
        pass
    if not closing.is_set():
        lost.set()
        closing.set()
        print("* Máy chủ đã đóng kết nối. Nhấn Enter để thoát.", flush=True)


def _send_line(sock: socket.socket, line: str) -> None:
    sock.sendall(line.encode("utf-8", errors="replace") + b"\n")


def _send_stdin(
    sock: socket.socket, closing: threading.Event, farewell: str | None
) -> None:
    """Gửi từng dòng stdin; hết stdin thì gửi lời chào ``farewell`` (nếu có)."""
    for raw in sys.stdin:
        if closing.is_set():
            return
        line = raw.rstrip("\r\n")
        # Server chỉ xét từ đầu tiên, nên "/quit " cũng là lời chào thoát.
        command = decode_line(line.encode(errors="replace")).partition(" ")[0]
        is_farewell = command == farewell
        if is_farewell:
            closing.set()
        _send_line(sock, line)
        if is_farewell:
            return
    closing.set()
    if farewell is not None:
        _send_line(sock, farewell)


def run_session(
    sock: socket.socket, nick: str | None = None, farewell: str | None = None
) -> None:
    """Trao đổi giữa stdin/stdout và một socket đã kết nối."""
    sock.settimeout(None)
    enable_nodelay(sock)
    closing, lost = threading.Event(), threading.Event()
    receiver = threading.Thread(
        target=_receive, args=(sock, closing, lost), daemon=True
    )
    receiver.start()
    try:
        if nick:
            _send_line(sock, f"/nick {nick}")
        _send_stdin(sock, closing, farewell)
    except OSError:
        lost.set()
    try:
        sock.shutdown(socket.SHUT_WR)  # báo đã gửi hết; server trả lời xong sẽ đóng
    except OSError:
        pass
    receiver.join(2.0)
    closing.set()
    if lost.is_set():
        raise ConnectionResetError("máy chủ đã đóng kết nối")


def run_client(host: str, port: int, nick: str | None = None, **opts) -> None:
    """Vào phòng chat; không kết nối được thì ném ``OSError``."""
    with socket.create_connection((host, port), timeout=5.0) as sock:
        run_session(sock, nick=nick, farewell="/quit")
