"""Sign-in and server-side roles.

Accounts live in the `app_users` table (Postgres) or in memory when no database is set.
Passwords are stored as salted scrypt hashes. A sign-in returns a signed token that
expires after 12 hours; every protected endpoint checks it and the role behind it.

Demo accounts are created on first start: one manager, one analyst and one employee
login per staff member (firstname.lastname@bankofdemo.in). They all share the password
in ZEROLEAK_DEMO_PASSWORD. Without it, no demo accounts are created.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException

from app import config

ROLES = ("manager", "analyst", "employee")
STAFF = ("manager", "analyst")
TOKEN_HOURS = 12
DOMAIN = config.BANK_DOMAIN

_lock = threading.Lock()
_memory: dict[str, dict] = {}
_SECRET = (os.getenv("ZEROLEAK_AUTH_SECRET") or secrets.token_urlsafe(32)).encode()


@dataclass(frozen=True)
class User:
    email: str
    name: str
    role: str
    employee_id: str | None = None


def enabled() -> bool:
    return os.getenv("ZEROLEAK_AUTH", "on") != "off"


# ------------------------------------------------------------------ passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
        return hmac.compare_digest(got.hex(), digest)
    except ValueError:
        return False


# ------------------------------------------------------------------ storage
def _engine():
    from app.store import database_engine

    return database_engine(config.DATABASE_URL)


def _ensure_table(conn) -> None:
    from sqlalchemy import text

    conn.execute(text(
        "CREATE TABLE IF NOT EXISTS app_users (email TEXT PRIMARY KEY, name TEXT NOT NULL, "
        "role TEXT NOT NULL CHECK (role IN ('manager','analyst','employee')), employee_id TEXT, "
        "password_hash TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now())"))


def _get(email: str) -> dict | None:
    email = email.strip().lower()
    if not config.DATABASE_URL:
        with _lock:
            return _memory.get(email)
    from sqlalchemy import text

    with _engine().begin() as conn:
        _ensure_table(conn)
        row = conn.execute(text("SELECT * FROM app_users WHERE email=:e"), {"e": email}).mappings().first()
        return dict(row) if row else None


def _put_many(rows: list[dict]) -> None:
    if not config.DATABASE_URL:
        with _lock:
            for r in rows:
                _memory.setdefault(r["email"], r)
        return
    from sqlalchemy import text

    with _engine().begin() as conn:
        _ensure_table(conn)
        conn.execute(text(
            "INSERT INTO app_users (email, name, role, employee_id, password_hash) "
            "VALUES (:email, :name, :role, :employee_id, :password_hash) ON CONFLICT (email) DO NOTHING"), rows)


def staff_email(name: str) -> str:
    return ".".join(name.lower().split()) + "@" + DOMAIN


def seed_demo_accounts(employees) -> int:
    """Create the demo logins if they are missing. Returns how many accounts exist for the demo."""
    password = os.getenv("ZEROLEAK_DEMO_PASSWORD", "")
    if not password:
        return 0
    if _get(f"manager@{DOMAIN}"):
        return len(employees) + 2
    h = hash_password(password)  # one hash shared by all demo logins keeps start-up quick
    rows = [dict(email=f"manager@{DOMAIN}", name="Branch Manager", role="manager", employee_id=None, password_hash=h),
            dict(email=f"analyst@{DOMAIN}", name="Security Analyst", role="analyst", employee_id=None, password_hash=h)]
    rows += [dict(email=staff_email(e.name), name=e.name, role="employee", employee_id=e.user_id, password_hash=h)
             for e in employees.itertuples()]
    _put_many(rows)
    return len(rows)


# ------------------------------------------------------------------ tokens
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def issue(user: User) -> str:
    body = _b64(json.dumps({"e": user.email, "n": user.name, "r": user.role, "i": user.employee_id,
                            "x": int(time.time()) + TOKEN_HOURS * 3600}).encode())
    return body + "." + _b64(hmac.new(_SECRET, body.encode(), hashlib.sha256).digest())


def verify(token: str) -> User | None:
    try:
        body, sig = token.split(".")
        if not hmac.compare_digest(sig, _b64(hmac.new(_SECRET, body.encode(), hashlib.sha256).digest())):
            return None
        d = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if d["x"] < time.time():
            return None
        return User(d["e"], d["n"], d["r"], d.get("i"))
    except (ValueError, KeyError):
        return None


def login(email: str, password: str) -> tuple[User, str] | None:
    row = _get(email)
    if not row or not check_password(password, row["password_hash"]):
        return None
    user = User(row["email"], row["name"], row["role"], row.get("employee_id"))
    return user, issue(user)


# ------------------------------------------------------------------ FastAPI checks
_TESTER = User("tests@local", "Tests", "analyst")


def current_user(authorization: str | None = Header(None)) -> User:
    if not enabled():
        return _TESTER
    token = (authorization or "").removeprefix("Bearer ").strip()
    user = verify(token) if token else None
    if not user:
        raise HTTPException(401, "Sign in first", headers={"WWW-Authenticate": "Bearer"})
    return user


def require(*roles: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Not part of your workspace")
        return user

    return check


staff_only = require(*STAFF)
analyst_only = require("analyst")


def self_or_staff(user: User, employee_id: str) -> None:
    """Employees may only see or act on their own account."""
    if user.role == "employee" and user.employee_id != employee_id:
        raise HTTPException(403, "You can only see your own account")
