"""Endpoint WebSocket ``/ws``: xác thực, vòng nhận frame, dispatch lệnh.

Mỗi frame client -> server được xử lý trong một ``AsyncSession`` mới; lỗi của
một frame (JSON hỏng, lỗi nghiệp vụ, lỗi bất ngờ) chỉ sinh frame ``error`` chứ
không đóng kết nối.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import APIRouter, WebSocket
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..errors import AppError, BadRequest, Unauthorized
from ..models import User
from ..services import ServiceContext, presence, users
from .handlers import HANDLERS
from .manager import CLOSE_UNAUTHORIZED, ConnectionManager

logger = logging.getLogger(__name__)
router = APIRouter()


def error_frame(frame_id: Any, code: str, message: str) -> dict[str, Any]:
    """Frame ``{"type": "error", "id", "code", "message"}``."""
    return {"type": "error", "id": frame_id, "code": code, "message": message}


def parse_frame(raw: str, max_bytes: int) -> tuple[str, Any, dict[str, Any]]:
    """Tách frame client thành ``(type, id, data)``.

    Frame quá lớn / không phải JSON object / thiếu ``type`` -> ``BadRequest``.
    """
    if len(raw.encode("utf-8")) > max_bytes:
        raise BadRequest(f"Frame quá lớn (tối đa {max_bytes} byte).")
    try:
        obj = json.loads(raw)
    except ValueError:
        raise BadRequest("Frame không phải JSON hợp lệ.") from None
    if not isinstance(obj, dict) or not isinstance(obj.get("type"), str):
        raise BadRequest("Frame phải là đối tượng JSON có trường 'type'.")
    data = obj.get("data") or {}
    if not isinstance(data, dict):
        raise BadRequest("Trường 'data' phải là đối tượng JSON.")
    return obj["type"], obj.get("id"), data


async def dispatch(
    ctx: ServiceContext,
    factory: async_sessionmaker[AsyncSession],
    user_id: int,
    raw: str,
) -> dict[str, Any]:
    """Xử lý một frame text và trả frame phản hồi (``ack`` hoặc ``error``)."""
    frame_id: Any = None
    try:
        kind, frame_id, data = parse_frame(raw, ctx.settings.max_ws_frame)
        handler = HANDLERS.get(kind)
        if handler is None:
            raise BadRequest(f"Lệnh không được hỗ trợ: {kind}")
        async with factory() as db:
            user = await db.get(User, user_id)
            if user is None:
                raise Unauthorized()
            result = await handler(ctx, db, user, data)
        return {"type": "ack", "id": frame_id, "data": result}
    except AppError as exc:
        return error_frame(frame_id, exc.code, exc.message)
    except Exception:  # noqa: BLE001 - giữ kết nối sống, chỉ báo lỗi chung
        logger.exception("Lỗi khi xử lý frame WebSocket")
        return error_frame(frame_id, "internal", "Lỗi máy chủ, vui lòng thử lại.")


async def _authenticate(websocket: WebSocket) -> User | None:
    """Đổi ``?token=`` thành User; sai -> None."""
    factory = websocket.app.state.session_factory
    async with factory() as db:
        try:
            return await users.resolve_token(db, websocket.query_params.get("token"))
        except Unauthorized:
            return None


async def _notify(
    ctx: ServiceContext,
    factory: async_sessionmaker[AsyncSession],
    user_id: int,
    connected: bool,
) -> None:
    """Phát presence khi user có kết nối đầu / mất kết nối cuối (nuốt mọi lỗi)."""
    try:
        async with factory() as db:
            user = await db.get(User, user_id)
            if user is None:
                return
            # Task chạy muộn hơn sự kiện gây ra nó: kiểm tra lại trạng thái kết
            # nối ngay trước khi phát để không báo "offline" (hay room.presence
            # joined=false) sai cho user đã kết nối lại, hoặc ngược lại.
            if connected != ctx.presence.is_connected(user_id):
                return
            if connected:
                await presence.on_user_connected(ctx, db, user)
            else:
                await presence.on_user_disconnected(ctx, db, user)
    except Exception:  # noqa: BLE001
        logger.exception("Không phát được presence cho user %s", user_id)


def _spawn_tracked(app_state, coro) -> None:
    """Chạy ``coro`` thành task *tách rời* kết nối rồi ghi vào ``ws_tasks``.

    Dọn dẹp khi ngắt kết nối (phát "offline") phải chạy tới cùng dù handler bị
    huỷ giữa chừng (server tắt, TestClient đóng); nếu không, một truy vấn CSDL
    bị cắt ngang sẽ để lại kết nối hỏng. ``lifespan`` chờ các task này xong
    trước khi đóng CSDL.
    """
    tasks: set[asyncio.Task] = app_state.ws_tasks
    task = asyncio.ensure_future(coro)
    tasks.add(task)
    task.add_done_callback(tasks.discard)


async def _receive_loop(
    websocket: WebSocket,
    manager: ConnectionManager,
    ctx: ServiceContext,
    user_id: int,
) -> None:
    """Nhận frame cho tới khi client ngắt kết nối hoặc socket bị gỡ khỏi sổ;
    mỗi frame trả một phản hồi."""
    factory = websocket.app.state.session_factory
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return
        if not manager.is_registered(websocket):  # đã đăng xuất / bị gỡ
            await manager.wait_closed(websocket)
            return
        raw = message.get("text")
        if raw is None:  # frame nhị phân không được hỗ trợ
            reply = error_frame(None, "bad_request", "Chỉ nhận frame văn bản JSON.")
        else:
            reply = await dispatch(ctx, factory, user_id, raw)
        await manager.send_to_socket(user_id, websocket, reply)


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """``GET /ws?token=<token>[&status=invisible]``.

    Token sai: ``accept`` rồi đóng mã 4401 (đóng *trước* accept thì trình duyệt
    chỉ thấy lỗi bắt tay HTTP 403 và không đọc được mã 4401).
    """
    tasks: set[asyncio.Task] = websocket.app.state.ws_tasks
    task = asyncio.current_task()
    tasks.add(task)  # để lifespan chờ xong việc dọn dẹp trước khi đóng CSDL
    try:
        await _serve(websocket)
    finally:
        tasks.discard(task)


async def _serve(websocket: WebSocket) -> None:
    """Toàn bộ vòng đời một kết nối: accept, xác thực, nhận frame, dọn dẹp."""
    await websocket.accept()
    user = await _authenticate(websocket)
    if user is None:
        await websocket.close(code=CLOSE_UNAUTHORIZED, reason="unauthorized")
        return
    app_state = websocket.app.state
    manager: ConnectionManager = app_state.manager
    ctx: ServiceContext = app_state.ctx
    registered = False
    try:
        # Kết nối đầu tiên của user luôn đặt lại trạng thái: ``invisible`` nếu
        # query yêu cầu, ngược lại ``online`` (xoá away/busy/invisible của phiên
        # trước). Làm TRƯỚC khi phát presence để bạn bè không thấy trạng thái
        # sai thoáng qua. Tab thêm vào giữ nguyên trạng thái hiện có.
        if not ctx.presence.is_connected(user.id):
            hidden = websocket.query_params.get("status") == "invisible"
            ctx.presence.set_status(user.id, "invisible" if hidden else "online")
        token = websocket.query_params["token"]
        manager.register(user.id, websocket, token)
        registered = True
        if ctx.presence.connect(user.id):
            await _notify(ctx, app_state.session_factory, user.id, connected=True)
        # Đăng xuất có thể xảy ra giữa lúc xác thực và lúc ghi vào sổ: kiểm
        # tra lại token để không bỏ sót socket này.
        if await _authenticate(websocket) is None:
            await manager.close_token(token)
        await _receive_loop(websocket, manager, ctx, user.id)
    finally:
        if registered:
            manager.unregister(user.id, websocket)
            if ctx.presence.disconnect(user.id):
                _spawn_tracked(
                    app_state,
                    _notify(ctx, app_state.session_factory, user.id, connected=False),
                )
