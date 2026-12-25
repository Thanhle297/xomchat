"""Kiểm thử ba server chat TCP, echo blocking và client."""

import io
import socket
import struct
import sys
import threading
import time

import pytest

from demos import (
    chat_client,
    tcp_chat_asyncio,
    tcp_chat_selectors,
    tcp_chat_threading,
    tcp_echo_blocking,
)
from demos.common import LineDecoder

CHAT_MODULES = [tcp_chat_threading, tcp_chat_selectors, tcp_chat_asyncio]
SERVER_MODULES = [*CHAT_MODULES, tcp_echo_blocking]


class Peer:
    """Client thử nghiệm đọc theo dòng, luôn có thời gian chờ."""

    def __init__(self, port: int, rcvbuf: int | None = None) -> None:
        self.sock = socket.socket()
        if rcvbuf:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)
        self.sock.settimeout(10)
        self.sock.connect(("127.0.0.1", port))
        self.decoder = LineDecoder(1 << 20)
        self.lines: list[bytes] = []

    def send(self, text: str) -> None:
        self.sock.sendall(f"{text}\n".encode())

    def raw_line(self) -> bytes | None:
        """Dòng kế tiếp, hoặc ``None`` khi server đã đóng."""
        while not self.lines:
            try:
                data = self.sock.recv(65536)
            except ConnectionResetError:
                return None
            if not data:
                return None
            self.lines += self.decoder.feed(data)
        return self.lines.pop(0)

    def line(self) -> str | None:
        raw = self.raw_line()
        return None if raw is None else raw.decode()


@pytest.fixture
def start():
    stops, socks = [], []

    def _start(module, **opts):
        stop, port = module.start_server_in_background(**opts)
        stops.append(stop)

        def connect(**kwargs):
            peer = Peer(port, **kwargs)
            socks.append(peer.sock)
            return peer

        return stop, port, connect

    yield _start
    for sock in socks:
        sock.close()
    for stop in stops:
        stop()


def join(connect, *names, **kwargs):
    """Đưa lần lượt từng người vào phòng, đổi tên và đọc hết thông báo."""
    peers = []
    for name in names:
        peer = connect(**kwargs)
        assert peer.line().startswith("* Chào ")
        for other in peers:
            assert other.line().endswith("đã vào phòng")
        peer.send(f"/nick {name}")
        for member in [*peers, peer]:
            assert member.line().endswith(f"đổi tên thành {name}")
        peers.append(peer)
    return peers


chat = pytest.mark.parametrize("module", CHAT_MODULES)


@chat
def test_broadcast_list_and_duplicate_nick(start, module):
    _, _, connect = start(module)
    an, binh, chi = join(connect, "an", "binh", "chi")
    an.send("chào cả xóm")
    assert binh.line() == "an: chào cả xóm"
    assert chi.line() == "an: chào cả xóm"
    an.send("/list")
    # Dòng kế tiếp là danh sách, nghĩa là người gửi không nhận lại tin mình.
    assert an.line() == "* Đang có 3 người: an, binh, chi"
    binh.send("/nick AN")
    assert binh.line().startswith("! ")


@chat
def test_quit_and_abrupt_disconnect(start, module):
    _, _, connect = start(module)
    an, binh, chi = join(connect, "an", "binh", "chi")
    an.send("/quit")
    assert an.line() == "* Tạm biệt"
    assert an.line() is None
    assert binh.line() == "* an đã rời phòng"
    assert chi.line() == "* an đã rời phòng"
    # SO_LINGER bằng 0: đóng bằng RST, giống client bị tắt ngang.
    binh.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    binh.sock.close()
    assert chi.line() == "* binh đã rời phòng"


@chat
def test_byte_by_byte_and_escape_filter(start, module):
    _, _, connect = start(module)
    an, binh = join(connect, "an", "binh")
    for byte in "Đường về xóm nhỏ\r\n".encode():
        an.sock.sendall(bytes([byte]))
    assert binh.line() == "an: Đường về xóm nhỏ"
    an.sock.sendall(b"\x1b[2Jxoa\x07\n")
    assert binh.line() == "an: [2Jxoa"


@chat
def test_long_line_disconnects_only_sender(start, module):
    _, _, connect = start(module)
    an, binh, chi = join(connect, "an", "binh", "chi")
    an.sock.sendall(b"a" * 5000 + b"\n")
    assert an.line() is None
    assert binh.line() == "* an đã rời phòng"
    assert chi.line() == "* an đã rời phòng"
    binh.send("vẫn ổn")
    assert chi.line() == "binh: vẫn ổn"


@chat
def test_echo_mode_returns_raw_bytes(start, module):
    _, _, connect = start(module, echo=True)
    peers = [connect() for _ in range(50)]
    for index, peer in enumerate(peers):
        peer.sock.sendall(b"%d \x1b\xff /quit\r\n/list\n" % index)
    for index, peer in enumerate(peers):
        assert peer.raw_line() == b"%d \x1b\xff /quit\r" % index
        assert peer.raw_line() == b"/list"


@chat
def test_client_that_never_reads_does_not_block_others(start, monkeypatch, module):
    # Rút ngắn hạn gửi của bản threading cho test chạy nhanh.
    monkeypatch.setattr(tcp_chat_threading, "SEND_TIMEOUT", 1.0)
    _, _, connect = start(module)
    cham, an, binh = join(connect, "cham", "an", "binh")
    cham.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    text = "x" * 4000
    dropped = False
    for _ in range(5000):
        an.send(text)
        line = binh.line()
        if line == "* cham đã rời phòng":
            dropped = True
            line = binh.line()
        assert line == f"an: {text}"
        if dropped:
            break
    assert dropped


@pytest.mark.parametrize("module", SERVER_MODULES)
def test_stop_twice_with_clients_leaves_no_thread(start, module):
    before = set(threading.enumerate())
    stop, _, connect = start(module)
    peers = [connect() for _ in range(3)]
    peers[0].send("một")
    assert peers[0].line() is not None
    began = time.monotonic()
    stop()
    stop()
    assert time.monotonic() - began < 2
    assert not [t for t in threading.enumerate() if t not in before]
    while peers[0].line() is not None:
        pass


@pytest.mark.parametrize("module", SERVER_MODULES)
def test_busy_port_raises(start, module):
    _, port, _ = start(module)
    with pytest.raises(OSError):
        module.start_server_in_background(port=port)


def test_echo_blocking_serves_one_client_at_a_time(start):
    _, _, connect = start(tcp_echo_blocking)
    first = connect()
    first.send("một")
    assert first.line() == "một"
    second = connect()
    second.send("hai")
    second.sock.settimeout(0.2)
    with pytest.raises(TimeoutError):
        second.line()
    second.sock.settimeout(5)
    first.sock.close()
    assert second.line() == "hai"


def test_echo_client(start, monkeypatch, capsys):
    _, port, _ = start(tcp_echo_blocking)
    monkeypatch.setattr(sys, "stdin", io.StringIO("chào\nxóm\n"))
    began = time.monotonic()
    tcp_echo_blocking.run_client("127.0.0.1", port)
    assert capsys.readouterr().out.splitlines()[:2] == ["chào", "xóm"]
    assert time.monotonic() - began < 2


@chat
@pytest.mark.parametrize("typed", ["xin chào\n", "xin chào\n/quit\n"])
def test_chat_client(start, monkeypatch, capsys, module, typed):
    _, port, connect = start(module)
    (binh,) = join(connect, "binh")
    monkeypatch.setattr(sys, "stdin", io.StringIO(typed))
    chat_client.run_client("127.0.0.1", port, nick="an")
    out = capsys.readouterr().out
    assert "đổi tên thành an" in out
    assert "* Tạm biệt" in out
    assert "Máy chủ đã đóng" not in out
    seen = [binh.line() for _ in range(4)]
    assert seen[2:] == ["an: xin chào", "* an đã rời phòng"]


@pytest.mark.parametrize("module", SERVER_MODULES)
def test_listen_backlog_is_not_reduced(start, monkeypatch, module):
    calls = []
    listen = socket.socket.listen

    def record(sock, *args):
        calls.append(args)
        listen(sock, *args)

    monkeypatch.setattr(socket.socket, "listen", record)
    start(module)
    assert calls[-1] == (512,)


@chat
def test_half_close_still_receives_all_replies(start, monkeypatch, module):
    open_listener = module.open_listener

    def small_buffer(host, port):
        listener = open_listener(host, port)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        return listener

    monkeypatch.setattr(module, "open_listener", small_buffer)
    _, _, connect = start(module, echo=True)
    peer = connect(rcvbuf=4096)
    data = (b"y" * 999 + b"\n") * 600
    peer.sock.sendall(data)
    peer.sock.shutdown(socket.SHUT_WR)
    time.sleep(0.5)  # để server đọc tới EOF khi client chưa nhận gì
    received = 0
    while (line := peer.raw_line()) is not None:
        received += len(line) + 1
    assert received == len(data)


@chat
def test_stop_right_after_connects_closes_everyone(start, caplog, module):
    for _ in range(30):
        stop, _, connect = start(module)
        peers = [connect() for _ in range(20)]
        stop()
        for peer in peers:
            peer.sock.settimeout(1)
            while peer.line() is not None:  # TimeoutError nghĩa là bị bỏ sót
                pass
            peer.sock.close()
    assert not [r for r in caplog.records if r.name == "asyncio"]


@chat
@pytest.mark.parametrize("command", ["/quit ", "/quit nhé"])
def test_chat_client_quit_with_argument(start, monkeypatch, capsys, module, command):
    _, port, _ = start(module)

    def typed():
        yield f"{command}\n"
        time.sleep(0.3)  # server kịp đóng trong khi stdin chưa hết
        yield "không được gửi\n"

    monkeypatch.setattr(sys, "stdin", typed())
    chat_client.run_client("127.0.0.1", port)
    out = capsys.readouterr().out
    assert "* Tạm biệt" in out
    assert "Máy chủ đã đóng" not in out


@chat
def test_chat_client_reports_server_going_away(start, monkeypatch, capsys, module):
    stop, port, _ = start(module)

    def typed():
        yield "xin chào\n"
        stop()
        time.sleep(0.3)  # luồng nhận kịp thấy server đã đóng
        yield "còn đó không\n"

    monkeypatch.setattr(sys, "stdin", typed())
    with pytest.raises(ConnectionResetError):
        chat_client.run_client("127.0.0.1", port)
    assert "Máy chủ đã đóng kết nối" in capsys.readouterr().out


def test_client_without_server_raises():
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    with pytest.raises(OSError):
        chat_client.run_client("127.0.0.1", port)
