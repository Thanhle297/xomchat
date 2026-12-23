"""Chạy server: ``python -m xomchat --host 127.0.0.1 --port 8765 --db x.db``.

Luôn chạy 1 worker vì trạng thái kết nối/hiện diện giữ trong bộ nhớ tiến trình
(hướng mở rộng: Redis pub/sub).

Kích thước frame WebSocket bị chặn ở hai tầng: uvicorn (``ws_max_size`` =
``max_ws_frame`` + 1024, vượt thì tự đóng kết nối với mã 1009) và ứng dụng
(frame > ``max_ws_frame`` trả ``error bad_request`` nhưng giữ kết nối).
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger("xomchat")
WS_FRAME_MARGIN = 1024  # dư cho uvicorn để ứng dụng còn trả được lỗi bad_request


def build_parser() -> argparse.ArgumentParser:
    """Định nghĩa tham số dòng lệnh."""
    parser = argparse.ArgumentParser(prog="xomchat", description="Máy chủ XómChat")
    parser.add_argument("--host", default="127.0.0.1", help="địa chỉ lắng nghe")
    parser.add_argument("--port", type=int, default=8765, help="cổng (mặc định 8765)")
    parser.add_argument(
        "--db", help="file SQLite hoặc URL SQLAlchemy (mặc định: biến XOMCHAT_DB)"
    )
    parser.add_argument(
        "--static", help="thư mục web build (vd web/dist), phục vụ ở '/'"
    )
    parser.add_argument("--reload", action="store_true", help="tự nạp lại khi sửa mã")
    parser.add_argument(
        "--log-level", default="info", choices=["debug", "info", "warning", "error"]
    )
    return parser


def apply_options(args: argparse.Namespace) -> None:
    """Chuyển tham số thành biến môi trường mà ``Settings.from_env`` đọc.

    Đi đường biến môi trường để tiến trình con của ``--reload`` cũng thấy.
    """
    if args.db:
        os.environ["XOMCHAT_DB"] = args.db
    if args.static:
        os.environ["XOMCHAT_STATIC"] = str(Path(args.static).resolve())
    os.environ["XOMCHAT_LOG_LEVEL"] = args.log_level.upper()


def main(argv: list[str] | None = None) -> None:
    """Điểm vào: đọc tham số rồi khởi động uvicorn (1 worker)."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.static and not (Path(args.static) / "index.html").is_file():
        parser.error(f"--static: không thấy {args.static}/index.html (đã build web?)")
    apply_options(args)

    package_parent = str(Path(__file__).resolve().parent.parent)
    sys.path.insert(0, package_parent)
    os.environ["PYTHONPATH"] = os.pathsep.join(
        p for p in (package_parent, os.environ.get("PYTHONPATH")) if p
    )

    import uvicorn

    from .config import Settings

    ws_max_size = Settings.from_env().max_ws_frame + WS_FRAME_MARGIN

    logging.basicConfig(
        level=args.log_level.upper(),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    logger.info(
        "Khởi động XómChat tại http://%s:%s (CSDL: %s, web: %s)",
        args.host,
        args.port,
        os.environ.get("XOMCHAT_DB", "mặc định"),
        os.environ.get("XOMCHAT_STATIC", "không"),
    )
    uvicorn.run(
        "xomchat.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        reload_dirs=[package_parent] if args.reload else None,
        workers=1,
        ws_max_size=ws_max_size,
        log_level=args.log_level,
    )


if __name__ == "__main__":
    main()
