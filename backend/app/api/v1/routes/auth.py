"""Control-room authentication for Telangana police / stadium ops."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthUser, get_current_user
from app.core.config import settings
from app.core.rate_limit import LoginThrottle
from app.core.security import create_access_token, verify_password
from app.infrastructure.persistence.database import get_db
from app.infrastructure.persistence.models import UserModel

router = APIRouter()
login_throttle = LoginThrottle(settings.login_max_failures, settings.login_window_sec)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=4, max_length=128)


class UserOut(BaseModel):
    username: str
    full_name: str
    role: str
    organization: str
    unit: str


class ProfileUpdate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=200)
    organization: str = Field(..., min_length=2, max_length=200)
    unit: str = Field(..., min_length=2, max_length=120)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    username = body.username.strip()
    key = f"{username.lower()}|{request.client.host if request.client else '-'}"
    wait = login_throttle.retry_after(key)
    if wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed sign-in attempts. Try again in {wait} seconds.",
            headers={"Retry-After": str(wait)},
        )
    result = await db.execute(select(UserModel).where(UserModel.username == username))
    user = result.scalar_one_or_none()
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        login_throttle.failed(key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    login_throttle.succeeded(key)

    token = create_access_token(
        subject=user.username,
        role=user.role,
        full_name=user.full_name,
        organization=user.organization,
        unit=user.unit,
    )
    return LoginResponse(
        access_token=token,
        user=UserOut(
            username=user.username,
            full_name=user.full_name,
            role=user.role,
            organization=user.organization,
            unit=user.unit,
        ),
    )


@router.get("/me", response_model=UserOut)
async def me(user: AuthUser = Depends(get_current_user)):
    return UserOut(
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        organization=user.organization,
        unit=user.unit,
    )


@router.patch("/me", response_model=UserOut)
async def update_me(
    body: ProfileUpdate,
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Let a signed-in person correct their own name, organisation and unit."""
    result = await db.execute(select(UserModel).where(UserModel.username == user.username))
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    account.full_name = body.full_name.strip()
    account.organization = body.organization.strip()
    account.unit = body.unit.strip()
    await db.commit()
    return UserOut(
        username=account.username,
        full_name=account.full_name,
        role=account.role,
        organization=account.organization,
        unit=account.unit,
    )
