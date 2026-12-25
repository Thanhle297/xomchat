"""Tạo sẵn một tài khoản thử cho máy dev: ``python server/scripts/seed.py --db x.db``.

Chỉ dùng cho CSDL phát triển: mật khẩu nằm công khai trong file này. Chạy lại
nhiều lần vẫn an toàn (tài khoản đã có thì giữ nguyên).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from xomchat.config import Settings, normalize_db_url  # noqa: E402
from xomchat.db import create_engine, create_session_factory, init_db  # noqa: E402
from xomchat.errors import Conflict  # noqa: E402
from xomchat.realtime import ConnectionManager  # noqa: E402
from xomchat.schemas import RegisterIn  # noqa: E402
from xomchat.services import make_context, users  # noqa: E402

DEMO_USERNAME = "demo"
DEMO_PASSWORD = "demo123"
DEMO_DISPLAY_NAME = "Tài khoản thử"


async def seed(db_url: str) -> bool:
    """Tạo tài khoản dùng thử; trả False nếu đã có từ trước."""
    engine = create_engine(db_url)
    try:
        await init_db(engine)
        ctx = make_context(Settings(db_url=db_url), notifier=ConnectionManager())
        async with create_session_factory(engine)() as db:
            account = RegisterIn(
                username=DEMO_USERNAME,
                password=DEMO_PASSWORD,
                display_name=DEMO_DISPLAY_NAME,
            )
            result = await users.register(ctx, db, account)
            await users.logout(db, result.token)  # không để lại phiên thừa
        return True
    except Conflict:
        return False
    finally:
        await engine.dispose()


def main() -> None:
    """Đọc ``--db`` rồi tạo tài khoản."""
    parser = argparse.ArgumentParser(description="Tạo tài khoản dùng thử")
    parser.add_argument("--db", required=True, help="file SQLite hoặc URL SQLAlchemy")
    args = parser.parse_args()
    created = asyncio.run(seed(normalize_db_url(args.db)))
    state = "Đã tạo" if created else "Đã có sẵn"
    print(f"{state} tài khoản '{DEMO_USERNAME}' (mật khẩu: xem {Path(__file__).name}).")


if __name__ == "__main__":
    main()
