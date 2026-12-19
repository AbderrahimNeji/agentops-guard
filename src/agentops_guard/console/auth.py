"""Authentication and role-based access for the console API.

- Passwords: scrypt (stdlib) with a per-user salt, constant-time comparison.
- Sessions: a signed JWT in an httpOnly cookie (also accepted as a Bearer token for scripts).
  The cookie works for Server-Sent Events, where browsers cannot set headers.
- Roles: viewer < operator < admin. Viewers read; operators decide on actions, inject
  incidents and drive the replay; admins also manage users.
- Login throttling: 5 failed attempts per username in 5 minutes -> HTTP 429.
"""
import base64
import hashlib
import hmac
import logging
import os
import secrets
import threading
import time

import jwt
from fastapi import Depends, HTTPException, Request

from agentops_guard.console.db import User, select, session

log = logging.getLogger(__name__)

ROLES = {"viewer": 0, "operator": 1, "admin": 2}
COOKIE = "agentops_session"
TOKEN_TTL_S = int(os.getenv("AUTH_TOKEN_TTL_S", str(8 * 3600)))
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}

_secret = os.getenv("AUTH_SECRET")
if not _secret:
    _secret = secrets.token_urlsafe(32)
    log.warning("AUTH_SECRET is not set: using a random secret, sessions end when the API restarts")


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        expected = base64.b64decode(digest)
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), dklen=len(expected),
                             n=int(n), r=int(r), p=int(p))
        return hmac.compare_digest(got, expected)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------- users
def create_user(username: str, password: str, role: str) -> User:
    if role not in ROLES:
        raise ValueError(f"unknown role {role!r}")
    if len(password) < 8:
        raise ValueError("password must be at least 8 characters")
    with session() as s:
        if s.exec(select(User).where(User.username == username)).first():
            raise ValueError(f"user {username!r} already exists")
        u = User(username=username, password_hash=hash_password(password), role=role)
        s.add(u)
        s.commit()
        s.refresh(u)
        return u


def bootstrap_users() -> None:
    """Create the accounts listed in AUTH_USERS ("name:password:role,...") if missing."""
    spec = os.getenv("AUTH_USERS", "").strip()
    if not spec:
        with session() as s:
            if not s.exec(select(User)).first():
                log.warning("No console users: set AUTH_USERS (see .env.example) to create accounts")
        return
    for item in spec.split(","):
        name, password, role = (x.strip() for x in item.split(":", 2))
        try:
            create_user(name, password, role)
        except ValueError as e:
            if "already exists" not in str(e):
                raise


def public(u: User) -> dict:
    return {"id": u.id, "username": u.username, "role": u.role, "created_at": u.created_at,
            "disabled": u.disabled}


# ---------------------------------------------------------------- login throttling
_failures: dict[str, list[float]] = {}
_lock = threading.Lock()
MAX_FAILURES, WINDOW_S = 5, 300


def _throttled(username: str) -> bool:
    now = time.time()
    with _lock:
        recent = [t for t in _failures.get(username, []) if now - t < WINDOW_S]
        _failures[username] = recent
        return len(recent) >= MAX_FAILURES


def _record_failure(username: str) -> None:
    with _lock:
        _failures.setdefault(username, []).append(time.time())


def authenticate(username: str, password: str) -> User:
    if _throttled(username):
        raise HTTPException(429, "too many failed attempts, try again in a few minutes")
    with session() as s:
        u = s.exec(select(User).where(User.username == username)).first()
    # verify even for unknown users so response time does not reveal which usernames exist
    ok = verify_password(password, u.password_hash if u else hash_password("timing-equaliser"))
    if not u or not ok or u.disabled:
        _record_failure(username)
        raise HTTPException(401, "invalid username or password")
    with _lock:
        _failures.pop(username, None)
    return u


# ---------------------------------------------------------------- tokens
def issue_token(u: User) -> str:
    now = int(time.time())
    return jwt.encode({"sub": str(u.id), "role": u.role, "iat": now, "exp": now + TOKEN_TTL_S},
                      _secret, algorithm="HS256")


def current_user(request: Request) -> User:
    token = request.cookies.get(COOKIE)
    auth = request.headers.get("authorization", "")
    if not token and auth.lower().startswith("bearer "):
        token = auth[7:]
    if not token:
        raise HTTPException(401, "not authenticated")
    try:
        claims = jwt.decode(token, _secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "invalid or expired session")
    with session() as s:
        u = s.get(User, int(claims["sub"]))
    if not u or u.disabled:
        raise HTTPException(401, "account disabled")
    return u


def require(role: str):
    def dep(u: User = Depends(current_user)) -> User:
        if ROLES[u.role] < ROLES[role]:
            raise HTTPException(403, f"requires the {role} role")
        return u
    return dep


viewer = require("viewer")
operator = require("operator")
admin = require("admin")
