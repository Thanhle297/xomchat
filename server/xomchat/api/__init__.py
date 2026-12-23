"""Router REST (tiền tố ``/api``). Chỉ nhận đầu vào, gọi service, trả schema."""

from fastapi import APIRouter

from . import auth, buddies, conversations, groups, rooms
from . import users as users_api

api_router = APIRouter(prefix="/api")
for _module in (auth, users_api, buddies, conversations, groups, rooms):
    api_router.include_router(_module.router)

__all__ = ["api_router"]
