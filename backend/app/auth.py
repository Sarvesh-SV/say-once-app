from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal
import bcrypt
import jwt
from pydantic import BaseModel

from app.config import Settings, get_settings

UserRole = Literal["owner", "staff"]


class SessionUser(BaseModel):
    """Authenticated user context extracted exclusively from verified JWT."""

    user_id: int
    shop_id: int
    shop_code: str
    username: str
    role: UserRole


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(user: SessionUser, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.user_id),
        "shop_id": user.shop_id,
        "shop_code": user.shop_code,
        "username": user.username,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=cfg.token_ttl_hours)).timestamp()),
    }
    return jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.jwt_algorithm)


def decode_access_token(token: str, settings: Settings | None = None) -> SessionUser:
    cfg = settings or get_settings()
    payload = jwt.decode(token, cfg.jwt_secret, algorithms=[cfg.jwt_algorithm])
    return SessionUser(
        user_id=int(payload["sub"]),
        shop_id=int(payload["shop_id"]),
        shop_code=str(payload["shop_code"]),
        username=str(payload["username"]),
        role=payload["role"],
    )
