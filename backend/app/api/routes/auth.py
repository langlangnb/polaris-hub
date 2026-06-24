from fastapi import APIRouter, HTTPException, status

from app.api.deps import AdminUser
from app.core.config import settings
from app.core.security import create_access_token
from app.schemas.auth import AdminLoginRequest, AdminProfile
from app.schemas.common import LoginResponse, MessageResponse


router = APIRouter()


@router.post("/login", response_model=LoginResponse)
def login(payload: AdminLoginRequest) -> LoginResponse:
    if payload.username != settings.admin_username or payload.password != settings.admin_password:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    return LoginResponse(access_token=create_access_token(payload.username))


@router.post("/logout", response_model=MessageResponse)
def logout(_: str = AdminUser) -> MessageResponse:
    return MessageResponse(message="已退出登录")


@router.get("/me", response_model=AdminProfile)
def me(username: str = AdminUser) -> AdminProfile:
    return AdminProfile(username=username)
