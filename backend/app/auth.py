"""Authentication and request protection.

Passwords are stored as PBKDF2-SHA256 hashes with a per-user salt. Login
returns a signed token (HMAC-SHA256, short payload, expiry). No Aadhaar or
other sensitive identifiers are collected.
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from collections import defaultdict

from fastapi import Depends, Header, HTTPException

from . import db

PBKDF2_ROUNDS = 240_000
TOKEN_TTL_SECONDS = 7 * 24 * 3600
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


def _b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS)
    return f"pbkdf2${PBKDF2_ROUNDS}${_b64(salt)}${_b64(digest)}"


def verify_password(password, stored):
    try:
        _, rounds, salt, digest = stored.split("$")
        check = hashlib.pbkdf2_hmac("sha256", password.encode(), _unb64(salt), int(rounds))
        return hmac.compare_digest(check, _unb64(digest))
    except (ValueError, AttributeError):
        return False


def make_token(user_id):
    payload = _b64(json.dumps({"uid": user_id, "exp": int(time.time()) + TOKEN_TTL_SECONDS,
                               "nonce": secrets.token_hex(4)}).encode())
    sig = _b64(hmac.new(db.local_secret().encode(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}"


def read_token(token):
    """Return the user id, or None when the token is bad or expired."""
    try:
        payload, sig = token.split(".")
        expected = _b64(hmac.new(db.local_secret().encode(), payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(_unb64(payload))
        if int(data.get("exp", 0)) < time.time():
            return None
        return int(data["uid"])
    except (ValueError, KeyError, TypeError):
        return None


def valid_email(email):
    return bool(EMAIL_RE.match(email or ""))


def create_user(email, password):
    email = (email or "").strip().lower()
    if not valid_email(email):
        raise HTTPException(400, "Please enter a valid email address.")
    if len(password or "") < 8:
        raise HTTPException(400, "Use a password with at least 8 characters.")
    if db.one("SELECT id FROM users WHERE email = ?", (email,)):
        raise HTTPException(409, "This email is already registered. Please log in.")
    uid = db.execute(
        "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
        (email, hash_password(password), db.now()))
    db.execute("INSERT INTO profiles (user_id, data, updated_at) VALUES (?, '{}', ?)", (uid, db.now()))
    db.audit(uid, "register", email)
    return uid


def authenticate(email, password):
    row = db.one("SELECT id, password_hash FROM users WHERE email = ?", ((email or "").strip().lower(),))
    if row and verify_password(password or "", row["password_hash"]):
        db.audit(row["id"], "login", "")
        return row["id"]
    return None


def user_from_header(authorization: str | None = Header(default=None)):
    """FastAPI dependency: the logged-in user, or None for a guest."""
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    uid = read_token(authorization.split(" ", 1)[1].strip())
    if not uid:
        return None
    row = db.one("SELECT id, email, role, created_at FROM users WHERE id = ?", (uid,))
    return row


def require_user(user=Depends(user_from_header)):
    if not user:
        raise HTTPException(401, "Please log in to use this feature.")
    return user


def require_admin(user=Depends(require_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "Administrator access only.")
    return user


# ---------- Simple in-memory rate limiting ----------
_hits = defaultdict(list)


def rate_limit(key, limit=60, window=60):
    """Allow `limit` calls per `window` seconds for one key.

    Local development stays fast, but a script cannot flood the API.
    """
    now = time.time()
    stamps = [t for t in _hits[key] if now - t < window]
    _hits[key].append(now)
    _hits[key] = stamps
    if len(stamps) >= limit:
        raise HTTPException(429, "Too many requests. Please wait a moment and try again.")
