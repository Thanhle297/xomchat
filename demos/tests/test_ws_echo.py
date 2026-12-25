"""Kiểm thử ba server echo WebSocket."""

import io
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest

from demos import ws_common, ws_echo_fastapi, ws_echo_socketio, ws_echo_websockets

HOST = "127.0.0.1"
MODULES = [ws_echo_websockets, ws_echo_fastapi, ws_echo_socketio]
TEXTS = ["xin chào Việt Nam", "😀👍🏽", "x" * 70_000]


@pytest.fixture(params=MODULES, ids=["websockets", "fastapi", "socketio"])
def server(request):
    stop, port = request.param.start_server_in_background(HOST, 0)
    yield request.param, port, stop
    stop()


@contextmanager
def open_echo(module, port):
    """Trả hàm ``echo(text) -> phản hồi`` của một client mới."""
    if module is ws_echo_socketio:
        with module.open_client(HOST, port) as client:
            yield client.echo
        return
    path = "/ws" if module is ws_echo_fastapi else "/"
    with ws_common.open_websocket(HOST, port, path) as websocket:

        def echo(text):
            websocket.send(text)
            return websocket.recv(timeout=2)

        yield echo


def test_parallel_clients(server):
    module, port, _ = server
    together = threading.Barrier(8, timeout=5)

    def talk(n):
        with open_echo(module, port) as echo:
            together.wait()  # cả 8 client cùng đang kết nối
            return [echo(f"{n} {text}") for text in TEXTS]

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(talk, range(8)))
    assert results == [[f"{n} {text}" for text in TEXTS] for n in range(8)]


def test_run_client(server, monkeypatch, capsys):
    module, port, _ = server
    monkeypatch.setattr("sys.stdin", io.StringIO("chào bạn 😀\nhai\n"))
    module.run_client(HOST, port)
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("chào bạn 😀  (") and lines[0].endswith(" ms)")
    assert lines[1].startswith("hai  (")


def test_compression_is_off(server):
    module, port, _ = server
    path = {ws_echo_fastapi: "/ws", ws_echo_socketio: ws_echo_socketio.PATH}
    with socket.create_connection((HOST, port), timeout=2) as sock:
        sock.sendall(
            f"GET {path.get(module, '/')} HTTP/1.1\r\nHost: {HOST}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "Sec-WebSocket-Extensions: permessage-deflate\r\n\r\n".encode()
        )
        reply = sock.recv(4096).lower()
    assert b" 101 " in reply
    assert b"permessage-deflate" not in reply


@pytest.mark.parametrize("module", MODULES)
def test_same_listen_backlog(monkeypatch, module):
    calls = []
    real_listen = socket.socket.listen

    def listen(sock, *args):
        calls.append(args)
        real_listen(sock, *args)

    monkeypatch.setattr(socket.socket, "listen", listen)
    stop, _ = module.start_server_in_background(HOST, 0)
    stop()
    # Lần gọi cuối quyết định hàng đợi; asyncio gọi lại listen sau khi bind.
    assert len(calls) >= 2
    assert calls[-1] == (ws_common.BACKLOG,) == (512,)


def test_stop_with_client_and_port_busy(server):
    module, port, stop = server
    with pytest.raises(OSError):
        module.start_server_in_background(HOST, port)
    with open_echo(module, port) as echo:
        assert echo("a") == "a"
        started = time.monotonic()
        stop()
        stop()
        assert time.monotonic() - started < 2
    names = {t.name for t in threading.enumerate()}
    assert not names & {"ws-server", "asgi-server"}
    with pytest.raises(OSError):
        module.run_client(HOST, port)


def test_socketio_client_answers_ping(monkeypatch):
    monkeypatch.setattr(ws_echo_socketio, "PING_INTERVAL", 0.2)
    monkeypatch.setattr(ws_echo_socketio, "PING_TIMEOUT", 0.3)
    stop, port = ws_echo_socketio.start_server_in_background(HOST, 0)
    try:
        with ws_echo_socketio.open_client(HOST, port) as client:
            deadline = time.monotonic() + 3
            # 4 nhịp ping: nếu không trả pong thì server đã ngắt từ lâu.
            while client.pongs < 4 and time.monotonic() < deadline:
                time.sleep(0.02)
            assert client.pongs >= 4
            assert client.echo("vẫn sống") == "vẫn sống"
    finally:
        stop()


def test_wrong_server_is_oserror():
    stop, port = ws_echo_fastapi.start_server_in_background(HOST, 0)
    try:
        with pytest.raises(OSError):
            ws_echo_websockets.run_client(HOST, port)
    finally:
        stop()
