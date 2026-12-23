"""Password hashing, JWT issuance and request guards (auth + sliding-window rate limits)."""
from __future__ import annotations

import hmac
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .cache import cache
from .config import get_settings
from .db import get_db
from .models import User

bearer = HTTPBearer(auto_error=False)


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode()[:72], bcrypt.gensalt(rounds=12)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode()[:72], hashed.encode())
    except ValueError:
        return False


def create_token(user_id: str) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {"sub": user_id, "iat": now, "exp": now + timedelta(minutes=s.jwt_expiry_minutes)}
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256")


def user_id_from_token(token: str) -> str | None:
    try:
        return jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"]).get("sub")
    except jwt.PyJWTError:
        return None


def current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)
) -> User:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    user_id = user_id_from_token(creds.credentials)
    if not user_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has expired. Sign in again.")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not found.")
    return user


def client_ip(request: Request) -> str:
    """Peer address. Never read X-Forwarded-For here: any client can set it.

    Behind a reverse proxy, set FORWARDED_ALLOW_IPS to the proxy's address and
    uvicorn fills in the real client from the header it trusts.
    """
    return request.client.host if request.client else "unknown"


def enforce_limit(key: str, limit: int, window: int) -> None:
    if not cache.allow(key, limit, window):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Too many requests. Try again in {window} seconds.",
            headers={"Retry-After": str(window)},
        )


def rate_limit(scope: str, limit: int, window: int):
    def guard(request: Request) -> None:
        enforce_limit(f"{scope}:{client_ip(request)}", limit, window)
    return guard


def require_admin(request: Request) -> None:
    """Admin token everywhere, except for a developer calling their own machine."""
    s = get_settings()
    if s.environment == "development" and client_ip(request) in ("127.0.0.1", "::1"):
        return
    token = request.headers.get("x-admin-token") or ""
    if not hmac.compare_digest(token.encode(), s.admin_token.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin token required.")
