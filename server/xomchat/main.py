"""Ứng dụng FastAPI của XómChat: ghép router REST, WebSocket, lỗi chuẩn, CORS, SPA.

``app = create_app()`` ở cuối file *không* mở CSDL lúc import; engine, ``init_db``,
``ConnectionManager`` và ``ServiceContext`` chỉ được tạo trong ``lifespan``.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import Scope

from .api import api_router
from .config import Settings
from .db import create_engine, create_session_factory, init_db
from .errors import AppError
from .realtime import logfilter
from .realtime.manager import ConnectionManager
from .realtime.ws import router as ws_router
from .services import make_context

logger = logging.getLogger("xomchat")

# Đường dẫn do backend phục vụ: không được trả index.html của SPA cho chúng.
RESERVED_PREFIXES = ("api", "ws", "docs", "redoc", "openapi.json", "healthz")
HTTP_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "bad_request",
    409: "conflict",
    429: "rate_limited",
}
HTTP_MESSAGES = {
    404: "Không tìm thấy đường dẫn yêu cầu.",
    405: "Phương thức không được hỗ trợ cho đường dẫn này.",
}


def setup_logging() -> None:
    """Bật log INFO cho logger ``xomchat`` nếu chưa ai cấu hình logging
    (chạy bằng ``python -m xomchat``; khi test, pytest đã có handler riêng)."""
    root = logging.getLogger()
    if root.handlers or logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    )
    logger.addHandler(handler)
    logger.setLevel(os.environ.get("XOMCHAT_LOG_LEVEL", "INFO").upper())
    logger.propagate = False


def error_response(status: int, code: str, message: str, **extra) -> JSONResponse:
    """Body lỗi chuẩn ``{"detail": {"code", "message", ...}}``."""
    return JSONResponse(
        status_code=status,
        content={"detail": {"code": code, "message": message, **extra}},
    )


async def shutdown_websockets(app: FastAPI, timeout: float = 5.0) -> None:
    """Đóng các WebSocket còn mở và chờ handler dọn dẹp xong (phát presence
    offline...) để không đóng CSDL khi chúng còn đang truy vấn."""
    await app.state.manager.close_all()
    pending = set(app.state.ws_tasks)
    if pending:
        await asyncio.wait(pending, timeout=timeout)


def make_lifespan(settings: Settings):
    """Dựng ``lifespan``: mở CSDL + dựng đối tượng dùng chung, đóng khi tắt."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings.db_url)
        await init_db(engine)
        manager = ConnectionManager()
        app.state.settings = settings
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)
        app.state.manager = manager
        app.state.ctx = make_context(settings, notifier=manager)
        app.state.ws_tasks = set()
        logger.info("XómChat sẵn sàng (CSDL: %s)", settings.db_url)
        try:
            yield
        finally:
            await shutdown_websockets(app)
            await engine.dispose()
            logger.info("XómChat đã dừng, đã đóng CSDL")

    return lifespan


def register_error_handlers(app: FastAPI) -> None:
    """Chuyển mọi lỗi về định dạng ``{"detail": {"code", "message"}}``."""

    @app.exception_handler(AppError)
    async def on_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status, content={"detail": exc.to_dict()}
        )

    @app.exception_handler(RequestValidationError)
    async def on_validation(request: Request, exc: RequestValidationError):
        # Bỏ "input"/"ctx" để không phản hồi lại dữ liệu nhạy cảm (mật khẩu).
        errors = [
            {"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]}
            for e in exc.errors()
        ]
        return error_response(
            422, "bad_request", "Dữ liệu gửi lên không hợp lệ.", errors=errors
        )

    @app.exception_handler(StarletteHTTPException)
    async def on_http_error(request: Request, exc: StarletteHTTPException):
        code = HTTP_CODES.get(exc.status_code, "bad_request")
        message = HTTP_MESSAGES.get(exc.status_code) or (
            exc.detail if isinstance(exc.detail, str) else "Yêu cầu không hợp lệ."
        )
        return error_response(exc.status_code, code, message)

    @app.exception_handler(Exception)
    async def on_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Lỗi không lường trước ở %s", request.url.path)
        return error_response(500, "internal", "Lỗi máy chủ, vui lòng thử lại.")


class SPAStaticFiles(StaticFiles):
    """``StaticFiles`` có fallback cho SPA (React Router dạng history).

    Đường dẫn không phải file và không thuộc ``RESERVED_PREFIXES`` thì trả
    ``index.html``. Chống path traversal do ``StaticFiles`` đảm nhiệm (đường dẫn
    thoát khỏi thư mục gốc bị coi là 404, ta chỉ trả ``index.html`` cố định).
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or is_reserved(path):
                raise
            return await super().get_response("index.html", scope)


def is_reserved(path: str) -> bool:
    """Đường dẫn (không có ``/`` đầu) thuộc API/WS/tài liệu của backend."""
    first = path.strip("/").split("/", 1)[0]
    return first in RESERVED_PREFIXES


def mount_static(app: FastAPI, static_dir: str) -> None:
    """Phục vụ web build sẵn ở ``/``; gắn SAU mọi route API/WS."""
    root = Path(static_dir)
    if not (root / "index.html").is_file():
        logger.warning("Bỏ qua XOMCHAT_STATIC: không có %s/index.html", root)
        return
    app.mount("/", SPAStaticFiles(directory=root, html=True), name="web")
    logger.info("Phục vụ giao diện web từ %s", root)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Tạo ứng dụng FastAPI. ``settings=None`` -> đọc từ biến môi trường."""
    settings = settings or Settings.from_env()
    setup_logging()
    logfilter.install()  # che token trong log truy cập WebSocket của uvicorn
    app = FastAPI(
        title="XómChat",
        description="Chat web kiểu messenger cổ điển: REST + WebSocket.",
        lifespan=make_lifespan(settings),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)
    app.include_router(api_router)
    app.include_router(ws_router)

    @app.get("/healthz", tags=["system"])
    async def healthz() -> dict[str, str]:
        """Kiểm tra sống (không đụng CSDL)."""
        return {"status": "ok"}

    if settings.static_dir:
        mount_static(app, settings.static_dir)  # luôn đặt cuối cùng
    return app


app = create_app()
