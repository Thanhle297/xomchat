"""Kiểm thử lệnh ``python -m demos`` bằng tiến trình con thật."""

import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

from demos import __main__ as cli
from demos import framing_demo

ROOT = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1"
TIMEOUT = 10
NAMES = [
    "echo-blocking",
    "chat-threading",
    "chat-selectors",
    "chat-asyncio",
    "chat",
    "udp",
    "framing",
    "ws-websockets",
    "ws-fastapi",
    "ws-socketio",
]
CHATS = ["chat-threading", "chat-selectors", "chat-asyncio"]
ECHOES = ["echo-blocking", "ws-websockets", "ws-fastapi", "ws-socketio"]


def command(*args):
    return [sys.executable, "-m", "demos", *args]


def run(*args, stdin="", env=None):
    """Chạy một lệnh tới khi kết thúc."""
    return subprocess.run(
        command(*args),
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        encoding="utf-8",
        timeout=TIMEOUT,
        env={**os.environ, **(env or {})},
    )


class Process:
    """Tiến trình con chạy lâu; đọc stdout qua luồng riêng để có timeout."""

    def __init__(self, *args, env=None):
        self.process = subprocess.Popen(
            command(*args),
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            env={**os.environ, **(env or {})},
        )
        self.lines = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        for line in self.process.stdout:
            self.lines.put(line.rstrip("\n"))
        self.lines.put(None)

    def line(self):
        line = self.lines.get(timeout=TIMEOUT)
        assert line is not None, self.process.stderr.read()
        return line

    def wait_for(self, text):
        """Đọc tới dòng chứa ``text``."""
        deadline = time.monotonic() + TIMEOUT
        while text not in (line := self.line()):
            assert time.monotonic() < deadline, f"không thấy {text!r}"
        return line

    def send(self, text):
        self.process.stdin.write(f"{text}\n")
        self.process.stdin.flush()

    def finish(self):
        """Đóng stdin, chờ thoát; trả (mã thoát, stderr)."""
        self.process.stdin.close()
        code = self.process.wait(TIMEOUT)
        return code, self.process.stderr.read()

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait(TIMEOUT)
        self.reader.join(TIMEOUT)
        for pipe in (self.process.stdin, self.process.stdout, self.process.stderr):
            pipe.close()


@contextmanager
def spawn(*args, env=None):
    process = Process(*args, env=env)
    try:
        yield process
    finally:
        process.close()


@contextmanager
def server(demo, *extra, env=None):
    """Chạy server ở cổng ngẫu nhiên, trả (tiến trình, cổng)."""
    with spawn(demo, "server", "--port", "0", *extra, env=env) as process:
        first = process.line()
        prefix = f"Đang nghe tại {HOST}:"
        assert first.startswith(prefix), first
        yield process, first.removeprefix(prefix)


def test_help_lists_every_demo():
    result = run("--help")
    assert result.returncode == 0
    listed = [line.split()[0] for line in result.stdout.splitlines() if line.strip()]
    assert set(NAMES) <= set(listed)
    for group in ("TCP:", "UDP:", "Đóng khung:", "WebSocket:", "ví dụ:"):
        assert group in result.stdout


def test_help_does_not_import_demo_modules():
    result = subprocess.run(
        [sys.executable, "-X", "importtime", "-m", "demos", "--help"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        timeout=TIMEOUT,
    )
    assert result.returncode == 0
    for name in ("fastapi", "socketio", "websockets", "demos.common"):
        assert name not in result.stderr


def test_framing_with_ascii_environment():
    result = run("framing", env={"PYTHONIOENCODING": "ascii"})
    assert result.returncode == 0, result.stderr
    assert "Xin chào" in result.stdout
    assert "Đóng khung theo tiền tố độ dài" in result.stdout


@pytest.mark.parametrize("demo", ECHOES)
def test_echo(demo):
    with server(demo) as (_, port):
        result = run(demo, "client", "--port", port, stdin="chào xóm\nhai\n")
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[0].startswith("chào xóm") and lines[1].startswith("hai")


def test_ascii_environment_server_and_client():
    env = {"PYTHONIOENCODING": "ascii"}
    with server("echo-blocking", env=env) as (process, port):
        result = run(
            "echo-blocking", "client", "--port", port, stdin="Việt Nam\n", env=env
        )
        process.wait_for("Đóng kết nối")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "Việt Nam\n"


@pytest.mark.parametrize("demo", CHATS)
@pytest.mark.parametrize("client_demo", ["chat", "alias"])
def test_chat(demo, client_demo):
    name = demo if client_demo == "alias" else "chat"
    with server(demo) as (_, port):
        with spawn("chat", "client", "--port", port, "--nick", "binh") as binh:
            binh.wait_for("đổi tên thành binh")
            result = run(
                name, "client", "--port", port, "--nick", "an", stdin="chào xóm\n"
            )
            binh.wait_for("an: chào xóm")
            code, errors = binh.finish()
    assert result.returncode == 0, result.stderr
    assert "đổi tên thành an" in result.stdout and "* Tạm biệt" in result.stdout
    assert code == 0, errors


@pytest.mark.parametrize("demo", CHATS)
def test_chat_echo_option(demo):
    with server(demo, "--echo") as (_, port):
        result = run("chat", "client", "--port", port, stdin="nguyên văn\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[0] == "nguyên văn"


def test_udp_chat():
    with server("udp") as (_, port):
        with spawn("udp", "client", "--port", port, "--nick", "binh") as binh:
            binh.send("sẵn sàng chưa")
            # Lệnh sau chỉ chạy khi binh đã vào phòng: chờ theo log server.
            _.wait_for("binh vào phòng")
            result = run(
                "udp",
                "client",
                "--port",
                port,
                "--nick",
                "an",
                "--burst",
                "3",
                stdin="chào xóm\n",
            )
            binh.wait_for("an: chào xóm")
            code, errors = binh.finish()
    assert result.returncode == 0, result.stderr
    assert "Thống kê: nhận" in result.stdout
    assert code == 0, errors


def test_udp_loss_and_seed_options():
    with server("udp", "--loss", "1", "--seed", "1") as (process, port):
        with spawn("udp", "client", "--port", port, "--nick", "binh") as binh:
            process.wait_for("binh vào phòng")
            result = run("udp", "client", "--port", port, "--burst", "2")
            code, errors = binh.finish()
            binh.wait_for("nhận 0 gói")
    assert result.returncode == 0, result.stderr
    assert code == 0, errors


def test_udp_echo_option():
    with server("udp", "--echo") as (_, port):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(TIMEOUT)
            sock.sendto(b"nguyen van", (HOST, int(port)))
            assert sock.recvfrom(1024)[0] == b"nguyen van"


@pytest.mark.parametrize("demo", ["ws-websockets", "ws-fastapi", "ws-socketio"])
def test_server_lost_midway(demo):
    with server(demo) as (process, port):
        with spawn(demo, "client", "--port", port) as client:
            client.send("một")
            client.wait_for("một")
            process.process.kill()
            process.process.wait(TIMEOUT)
            client.send("hai")
            code, errors = client.finish()
    assert code == 1
    assert "mất kết nối tới server" in errors
    assert "Traceback" not in errors


def test_quiet_server_prints_only_address():
    with server("echo-blocking", "--quiet") as (process, port):
        result = run("echo-blocking", "client", "--port", port, stdin="a\n")
        process.process.kill()
        assert process.lines.get(timeout=TIMEOUT) is None
    assert result.stdout == "a\n"


def run_without_reader(*args, stdin="", env=None):
    """Chạy lệnh với stdout là ống đã đóng đầu đọc."""
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        return subprocess.run(
            command(*args),
            cwd=ROOT,
            input=stdin,
            stdout=write_end,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            timeout=TIMEOUT,
            env={**os.environ, **(env or {})},
        )
    finally:
        os.close(write_end)


POSIX_PIPE = pytest.mark.skipif(sys.platform == "win32", reason="chỉ thử trên POSIX")


@POSIX_PIPE
@pytest.mark.parametrize("unbuffered", ["1", ""])
@pytest.mark.parametrize("args", [["framing"], ["--help"]])
def test_closed_stdout_without_server(args, unbuffered):
    result = run_without_reader(*args, env={"PYTHONUNBUFFERED": unbuffered})
    assert (result.returncode, result.stderr) == (0, "")


@POSIX_PIPE
@pytest.mark.parametrize(
    "demo", ["chat", "udp", "echo-blocking", "ws-websockets", "ws-socketio"]
)
def test_client_closed_stdout(demo):
    name = "chat-asyncio" if demo == "chat" else demo
    with server(name) as (_, port):
        result = run_without_reader(demo, "client", "--port", port, stdin="a\nb\n")
    assert (result.returncode, result.stderr) == (0, "")


@POSIX_PIPE
def test_server_closed_stdout_keeps_serving():
    process = subprocess.Popen(
        command("echo-blocking", "server", "--port", "0"),
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
    )
    try:
        port = process.stdout.readline().strip().rpartition(":")[2]
        process.stdout.close()
        for _ in range(2):  # lần kết nối nào cũng sinh log ra ống đã đóng
            result = run("echo-blocking", "client", "--port", port, stdin="a\n")
            assert result.stdout == "a\n"
        process.send_signal(signal.SIGINT)
        assert process.wait(TIMEOUT) == 0
        assert process.stderr.read() == ""
    finally:
        process.kill()
        process.wait(TIMEOUT)
        process.stderr.close()


@pytest.mark.parametrize("demo", ["chat", "echo-blocking", "udp", "ws-fastapi"])
@pytest.mark.parametrize("host", ["a..b", "x" * 64])
def test_invalid_host_name(demo, host):
    result = run(demo, "client", "--host", host, stdin="a\n")
    assert result.returncode == 1, result.stderr
    assert "Lỗi:" in result.stderr
    assert "Traceback" not in result.stderr


def test_socket_errors_keep_their_meaning(monkeypatch, capsys):
    def broken():
        raise BrokenPipeError("ống socket hỏng")

    args = cli.build_parser().parse_args(["chat", "client"])
    assert "mất kết nối" in cli._failure(args, BrokenPipeError())
    monkeypatch.setattr(framing_demo, "run_demo", broken)
    assert cli.main(["framing"]) == 1
    assert "demo framing gặp lỗi socket" in capsys.readouterr().err


def closed_port(kind):
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.bind((HOST, 0))
        return str(sock.getsockname()[1])


@pytest.mark.parametrize("demo", ["chat", "udp", *CHATS, *ECHOES])
def test_no_server(demo):
    kind = socket.SOCK_DGRAM if demo == "udp" else socket.SOCK_STREAM
    result = run(demo, "client", "--port", closed_port(kind), stdin="a\n")
    assert result.returncode == 1
    assert "Lỗi: không kết nối được" in result.stderr
    assert "Traceback" not in result.stderr


def test_busy_port():
    with server("echo-blocking") as (_, port):
        result = run("echo-blocking", "server", "--port", port)
    assert result.returncode == 1
    assert "không mở được server" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["khong-co"],
        ["chat", "server"],
        ["chat-asyncio"],
        ["echo-blocking", "server", "--port", "65536"],
        ["echo-blocking", "server", "--port", "-1"],
        ["udp", "server", "--loss", "1.5"],
        ["udp", "server", "--loss", "nan"],
        ["udp", "client", "--burst", "0"],
        ["echo-blocking", "server", "--echo"],
    ],
)
def test_bad_arguments(args):
    result = run(*args)
    assert result.returncode == 2
    assert "Traceback" not in result.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="Windows không gửi được SIGINT")
@pytest.mark.parametrize("demo", [n for n in NAMES if n not in ("chat", "framing")])
def test_ctrl_c_stops_server(demo):
    with server(demo) as (process, _):
        process.wait_for("Ctrl+C")
        process.process.send_signal(signal.SIGINT)
        code, errors = process.finish()
        process.wait_for("Đã dừng server.")
    assert code == 0, errors
    assert "Traceback" not in errors
