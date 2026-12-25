"""Authentication, bcrypt password hashing, signed tokens, HttpOnly cookies, rate limiting, and role guards."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from collections import defaultdict, deque
from threading import Lock
import bcrypt
from fastapi import Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from . import database

_DEV_SECRET = secrets.token_hex(32)
TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
COOKIE_NAME = "krikbuzz_token"
bearer_scheme = HTTPBearer(auto_error=False)

_rate_lock = Lock()
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


def _secret() -> bytes:
    return os.getenv("AUTH_SECRET", _DEV_SECRET).encode("utf-8")


def hash_password(password: str) -> str:
    pw = password.encode("utf-8")
    if len(pw) > 72:
        raise ValueError("Password must be 72 bytes or fewer")
    return bcrypt.hashpw(pw, bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, stored: str) -> bool:
    try:
        pw = password.encode("utf-8")
        if len(pw) > 72:
            return False
        return bcrypt.checkpw(pw, stored.encode("ascii"))
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def create_token(user: database.User, ttl_seconds: int = TOKEN_TTL_SECONDS) -> str:
    payload = {
        "sub": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "ver": user.token_version,
        "exp": int(time.time()) + ttl_seconds,
    }
    body = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64url_encode(hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def decode_token(token: str) -> dict | None:
    try:
        body, sig = token.split(".", 1)
        expected_sig = _b64url_encode(hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected_sig):
            return None
        payload = json.loads(_b64url_decode(body))
        if payload.get("exp", 0) < time.time():
            return None
        return payload
    except Exception:
        return None


def set_auth_cookie(response: Response, token: str):
    is_secure = (
        os.getenv("VERCEL") == "1"
        or os.getenv("COOKIE_SECURE", "").lower() == "true"
        or os.getenv("ENV", "").lower() == "production"
    )
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_secure,
        max_age=TOKEN_TTL_SECONDS,
        path="/",
    )


def clear_auth_cookie(response: Response):
    response.delete_cookie(key=COOKIE_NAME, path="/")


def check_rate_limit(bucket: str, key: str, limit: int = 10, window_seconds: int = 60):
    now = time.time()
    cutoff = now - window_seconds
    full_key = f"{bucket}:{key}"
    with _rate_lock:
        dq = _rate_buckets[full_key]
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= limit:
            raise HTTPException(429, "Too many attempts. Please wait a moment and try again.")
        dq.append(now)


def reset_rate_limits():
    with _rate_lock:
        _rate_buckets.clear()


def auth_user_payload(user: database.User) -> dict:
    return {
        "id": str(user.id),
        "name": user.name,
        "email": user.email,
        "role": user.role,
    }


def public_user(user: database.User) -> dict:
    return {
        "id": str(user.id),
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at,
    }


def _extract_token(request: Request, creds: HTTPAuthorizationCredentials | None) -> str | None:
    if creds and creds.credentials:
        return creds.credentials
    return request.cookies.get(COOKIE_NAME)


def get_optional_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> database.User | None:
    token = _extract_token(request, creds)
    if not token:
        return None
    payload = decode_token(token)
    if not payload:
        return None
    with database.Session() as db:
        user = db.get(database.User, payload.get("sub"))
        if not user or not user.is_active or user.token_version != payload.get("ver"):
            return None
        return user


def require_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> database.User:
    token = _extract_token(request, creds)
    if not token:
        raise HTTPException(401, "Authentication required")
    payload = decode_token(token)
    if not payload:
        raise HTTPException(401, "Invalid or expired session")
    with database.Session() as db:
        user = db.get(database.User, payload.get("sub"))
        if not user:
            raise HTTPException(401, "User not found")
        if not user.is_active:
            raise HTTPException(403, "Account is disabled")
        if user.token_version != payload.get("ver"):
            raise HTTPException(401, "Session has been signed out")
        return user


def require_admin(user: database.User = Depends(require_user)) -> database.User:
    if user.role != "admin":
        raise HTTPException(403, "Admin access required")
    return user


def seed_admin():
    """Ensure bootstrap admin exists when ADMIN_EMAIL and ADMIN_PASSWORD are set."""
    email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("ADMIN_PASSWORD", "")
    name = os.getenv("ADMIN_NAME", "Krikbuzz Admin").strip() or "Krikbuzz Admin"
    if not email or len(password) < 8:
        return
    with database.Session.begin() as db:
        existing = db.scalar(select(database.User).where(database.User.email == email))
        if existing:
            existing.role = "admin"
            existing.is_active = True
        else:
            db.add(
                database.User(
                    name=name,
                    email=email,
                    password_hash=hash_password(password),
                    role="admin",
                    is_active=True,
                    created_at=time.time(),
                )
            )
