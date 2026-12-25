"""Lệnh chung cho mọi demo mạng: ``python -m demos <demo> server|client``.

Mỗi demo được khai báo một dòng trong bảng ``DEMOS``. Module chỉ được import
khi thực sự chạy, nên ``--help`` nhanh và các demo socket thuần không kéo theo
FastAPI hay Socket.IO.

Phía server: các module chỉ ghi sự kiện qua logger ``demos``; việc in ra màn
hình và chờ Ctrl+C nằm ở đây. Dòng đầu tiên in ra luôn là
``Đang nghe tại <host>:<port>`` để chương trình khác đọc được cổng thật.

Khi stdout bị đóng giữa chừng (vd ``| head -1``), đó không phải lỗi mạng:
client và ``framing`` thoát gọn với mã 0 ở lần in kế tiếp của luồng chính (nếu
chỉ luồng nhận còn in thì chạy tới khi hết stdin); server thì chạy tiếp và im
lặng cho tới Ctrl+C.
"""

import argparse
import importlib
import logging
import os
import signal
import sys
import threading
from typing import NamedTuple

TCP_PORT = 9000
WS_PORT = 9010


class Demo(NamedTuple):
    """Một demo: nhóm, mô tả và module chạy từng vai."""

    group: str
    summary: str
    server: str | None = None
    client: str | None = None
    port: int = TCP_PORT


def _chat_server(module: str, summary: str) -> Demo:
    return Demo("TCP", summary, module, "chat_client")


def _ws_echo(module: str, summary: str) -> Demo:
    return Demo("WebSocket", summary, module, module, WS_PORT)


DEMOS = {
    "echo-blocking": Demo(
        "TCP",
        "echo kiểu chặn, phục vụ lần lượt từng client",
        "tcp_echo_blocking",
        "tcp_echo_blocking",
    ),
    "chat-threading": _chat_server(
        "tcp_chat_threading", "server chat: mỗi kết nối một luồng"
    ),
    "chat-selectors": _chat_server(
        "tcp_chat_selectors", "server chat: một luồng với selectors"
    ),
    "chat-asyncio": _chat_server("tcp_chat_asyncio", "server chat: asyncio"),
    "chat": Demo("TCP", "client dùng chung cho 3 server chat", client="chat_client"),
    "udp": Demo(
        "UDP", "chat UDP, đánh số gói, mô phỏng mất gói", "udp_chat", "udp_chat"
    ),
    "framing": Demo("Đóng khung", "dính gói, vỡ gói và cách sửa (tự chạy)"),
    "ws-websockets": _ws_echo("ws_echo_websockets", "echo bằng websockets"),
    "ws-fastapi": _ws_echo("ws_echo_fastapi", "echo bằng FastAPI trên uvicorn"),
    "ws-socketio": _ws_echo("ws_echo_socketio", "echo bằng Socket.IO"),
}

EXAMPLES = """ví dụ:
  python -m demos chat-asyncio server
  python -m demos chat client --nick an
  python -m demos udp server --loss 0.2 --seed 1
  python -m demos udp client --nick an --burst 20
  python -m demos framing
  python -m demos ws-fastapi server --port 0

Xem tham số của từng demo: python -m demos <demo> server --help"""


def _port(text: str) -> int:
    if not text.isdecimal() or int(text) > 65535:
        raise argparse.ArgumentTypeError(f"cổng phải từ 0 đến 65535: {text!r}")
    return int(text)


def _loss(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = -1.0
    if not 0.0 <= value <= 1.0:
        raise argparse.ArgumentTypeError(f"tỉ lệ mất gói phải từ 0 đến 1: {text!r}")
    return value


def _burst(text: str) -> int:
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"số tin phải là số nguyên từ 1: {text!r}")
    return int(text)


def _overview() -> str:
    """Danh sách demo chia theo nhóm, dùng cho ``--help``."""
    lines, group = ["Các demo mạng của XómChat."], None
    for name, demo in DEMOS.items():
        if demo.group != group:
            group = demo.group
            lines.append(f"\n{group}:")
        lines.append(f"  {name:<16}{demo.summary}")
    return "\n".join(lines)


def _add_server(roles, name: str, demo: Demo) -> None:
    server = roles.add_parser("server", help="chạy server (Ctrl+C để dừng)")
    server.add_argument("--host", default="127.0.0.1", help="mặc định 127.0.0.1")
    server.add_argument(
        "--port",
        type=_port,
        default=demo.port,
        help=f"mặc định {demo.port}; 0 là cổng ngẫu nhiên",
    )
    server.add_argument("--quiet", action="store_true", help="chỉ in cảnh báo")
    if name == "udp" or name.startswith("chat-"):
        server.add_argument(
            "--echo", action="store_true", help="trả lại cho người gửi (đo đạc)"
        )
    if name == "udp":
        server.add_argument("--loss", type=_loss, default=0.0, help="tỉ lệ 0..1")
        server.add_argument("--seed", type=int, help="để lặp lại đúng các gói mất")


def _add_client(roles, name: str, demo: Demo) -> None:
    client = roles.add_parser("client", help="chạy client, đọc từng dòng stdin")
    client.add_argument("--host", default="127.0.0.1", help="mặc định 127.0.0.1")
    client.add_argument(
        "--port", type=_port, default=demo.port, help=f"mặc định {demo.port}"
    )
    if demo.client in ("chat_client", "udp_chat"):
        client.add_argument("--nick", help="tên hiển thị")
    if name == "udp":
        client.add_argument("--burst", type=_burst, help="gửi nhanh N tin đánh số")


def build_parser() -> argparse.ArgumentParser:
    """Dựng cây lệnh ``<demo> server|client`` từ bảng ``DEMOS``."""
    parser = argparse.ArgumentParser(
        prog="python -m demos",
        description=_overview(),
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    demos = parser.add_subparsers(dest="demo", metavar="<demo>", required=True)
    for name, demo in DEMOS.items():
        sub = demos.add_parser(name, description=demo.summary)
        if not (demo.server or demo.client):
            continue
        roles = sub.add_subparsers(dest="role", metavar="<vai>", required=True)
        if demo.server:
            _add_server(roles, name, demo)
        if demo.client:
            _add_client(roles, name, demo)
    return parser


def _load(module: str):
    return importlib.import_module(f"demos.{module}")


def _setup_streams() -> None:
    """Dùng UTF-8 cho cả ba luồng chuẩn (console Windows mặc định không phải)."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


class _Stdout:
    """Bọc stdout để việc đầu đọc đã đóng không bị nhầm với lỗi socket.

    Chỉ lỗi ghi ra stdout đi qua đây; ``BrokenPipeError`` của socket vẫn tới
    ``main`` như một lỗi mạng.
    """

    def __init__(self, stream) -> None:
        self.stream = stream
        self.exit_on_close = True

    def write(self, text: str) -> int:
        self._guard(self.stream.write, text)
        return len(text)

    def flush(self) -> None:
        self._guard(self.stream.flush)

    def __getattr__(self, name: str):
        return getattr(self.stream, name)

    def _guard(self, action, *args) -> None:
        try:
            action(*args)
        except OSError:  # Windows báo EINVAL thay vì BrokenPipeError
            # Trỏ sang devnull để các lần ghi sau, cả lúc thoát, không lỗi nữa.
            with open(os.devnull, "w") as null:
                os.dup2(null.fileno(), self.stream.fileno())
            # Luồng phụ phải chạy tiếp, vd để vẫn đọc hết dữ liệu từ socket.
            on_main = threading.current_thread() is threading.main_thread()
            if self.exit_on_close and on_main:
                self.exit_on_close = False
                raise SystemExit(0) from None


def _setup_logging(quiet: bool) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
    logger = logging.getLogger("demos")
    logger.addHandler(handler)
    logger.setLevel(logging.WARNING if quiet else logging.INFO)
    logger.propagate = False


def _wait_for_ctrl_c() -> None:
    """Ngủ từng nhịp ngắn: ``wait()`` vô hạn không nhận Ctrl+C trên Windows."""
    never = threading.Event()
    try:
        while True:
            never.wait(0.5)
    except KeyboardInterrupt:
        pass


def _server_options(args: argparse.Namespace) -> dict:
    names = ("echo", "loss", "seed")
    return {name: getattr(args, name) for name in names if hasattr(args, name)}


def run_server(args: argparse.Namespace) -> None:
    """Khởi động server, in địa chỉ, chờ Ctrl+C rồi dừng."""
    # Tiến trình chạy nền có thể bị đặt sẵn là bỏ qua SIGINT.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    module = _load(DEMOS[args.demo].server)
    stop, port = module.start_server_in_background(
        args.host, args.port, **_server_options(args)
    )
    try:
        print(f"Đang nghe tại {args.host}:{port}", flush=True)
        _setup_logging(args.quiet)
        if not args.quiet:
            print("Nhấn Ctrl+C để dừng.", flush=True)
        _wait_for_ctrl_c()
    finally:
        stop()
    if not args.quiet:
        print("Đã dừng server.", flush=True)


def run_client(args: argparse.Namespace) -> None:
    """Chạy client của demo với các tham số riêng nếu có."""
    names = ("nick", "burst")
    options = {name: getattr(args, name) for name in names if hasattr(args, name)}
    _load(DEMOS[args.demo].client).run_client(args.host, args.port, **options)


def _lost_midway(error: OSError) -> bool:
    """Đang trò chuyện thì đứt, khác với không kết nối được ngay từ đầu."""
    broken = (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)
    if isinstance(error, broken):
        return True
    # Client WebSocket đổi lỗi của thư viện thành ConnectionError thường.
    closed = type(error.__cause__).__name__.startswith("ConnectionClosed")
    return closed or str(error) == "Server đã đóng kết nối"


def _failure(args: argparse.Namespace, error: OSError) -> str:
    """Thông báo tiếng Việt cho lỗi mạng."""
    if args.demo == "framing":
        return f"Lỗi: demo framing gặp lỗi socket ({error})"
    address = f"{args.host}:{args.port}"
    if args.role == "server":
        return f"Lỗi: không mở được server tại {address} ({error})"
    if _lost_midway(error):
        return f"Lỗi: mất kết nối tới server {address} ({error})"
    server = "chat-asyncio" if args.demo == "chat" else args.demo
    return (
        f"Lỗi: không kết nối được tới {address} ({error})\n"
        f"Đã chạy server chưa? Lệnh: python -m demos {server} server"
    )


def _run(args: argparse.Namespace) -> int:
    try:
        if args.demo == "framing":
            _load("framing_demo").run_demo()
        elif args.role == "server":
            run_server(args)
        else:
            run_client(args)
    except KeyboardInterrupt:
        return 130
    except UnicodeError:  # tên máy có nhãn rỗng hoặc dài quá 63 ký tự
        print(f"Lỗi: tên máy không hợp lệ: {args.host}", file=sys.stderr)
        return 1
    except OSError as error:
        print(_failure(args, error), file=sys.stderr, flush=True)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    """Trả mã thoát: 0 ổn, 1 lỗi mạng, 130 bị Ctrl+C; sai tham số thì 2."""
    _setup_streams()
    original = sys.stdout
    output = sys.stdout = _Stdout(original)
    try:
        args = build_parser().parse_args(argv)
        # Server không được dừng chỉ vì không còn ai đọc log.
        output.exit_on_close = getattr(args, "role", None) != "server"
        return _run(args)
    finally:
        output.exit_on_close = False
        output.flush()
        sys.stdout = original


if __name__ == "__main__":
    sys.exit(main())
