"""Kết nối CSDL bất đồng bộ (SQLAlchemy async + aiosqlite) và khởi tạo."""

from __future__ import annotations

from typing import Any

from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from .models import Base, Conversation

# (tên, chủ đề, danh mục) của 6 phòng cộng đồng tạo sẵn.
DEFAULT_ROOMS = [
    ("Quán cà phê Hà Nội", "Chuyện phiếm bên ly cà phê phố cổ", "Địa phương"),
    ("Sài Gòn đêm", "Dân Sài Gòn thức khuya tán gẫu", "Địa phương"),
    ("Lập trình Python", "Hỏi đáp, chia sẻ về Python", "Công nghệ"),
    ("Góc âm nhạc", "Nhạc hay, nghe chung", "Giải trí"),
    ("Ôn thi cao học", "Trao đổi tài liệu và kinh nghiệm ôn thi", "Học tập"),
    ("Tán gẫu", "Nói chuyện trên trời dưới biển", "Chung"),
]


def _set_sqlite_pragma(dbapi_conn: Any, _record: Any) -> None:
    """Chạy mỗi khi mở kết nối SQLite: bật khoá ngoại và chế độ WAL."""
    cursor = dbapi_conn.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        try:
            cursor.execute("PRAGMA journal_mode=WAL")  # :memory: sẽ bỏ qua
        except Exception:  # noqa: BLE001 - WAL không bắt buộc
            pass
    finally:
        cursor.close()


def create_engine(url: str, **kwargs: Any) -> AsyncEngine:
    """Tạo AsyncEngine. SQLite ``:memory:`` dùng StaticPool để mọi phiên chia
    sẻ cùng một kết nối (nếu không mỗi kết nối sẽ thấy một DB rỗng riêng)."""
    if url.startswith("sqlite") and (":memory:" in url or url.endswith("://")):
        kwargs.setdefault("poolclass", StaticPool)
        kwargs.setdefault("connect_args", {"check_same_thread": False})
    engine = create_async_engine(url, **kwargs)
    if url.startswith("sqlite"):
        event.listen(engine.sync_engine, "connect", _set_sqlite_pragma)
    return engine


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Nhà máy tạo AsyncSession; ``expire_on_commit=False`` để đọc đối tượng
    sau commit mà không cần truy vấn lại."""
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_db(engine: AsyncEngine) -> None:
    """Tạo bảng và 6 phòng mặc định. Idempotent: chạy nhiều lần vẫn an toàn."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with create_session_factory(engine)() as session:
        count = await session.scalar(
            select(func.count()).select_from(Conversation).where(
                Conversation.kind == "room"
            )
        )
        if not count:
            session.add_all(
                Conversation(kind="room", name=n, topic=t, category=c)
                for n, t, c in DEFAULT_ROOMS
            )
            await session.commit()
