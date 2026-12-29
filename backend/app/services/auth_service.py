from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Dict, Optional, Tuple

from fastapi import Depends, Header, HTTPException, status

from app.db.auth_project_store import get_user_by_id
from app.models.auth_schemas import UserPublic

PBKDF2_ITERATIONS = 200_000
_DEFAULT_DEV_JWT_SECRET = "locentis-dev-jwt-secret-change-in-prod"


def _get_jwt_secret() -> str:
    configured = os.getenv("JWT_SECRET", "").strip()
    return configured or _DEFAULT_DEV_JWT_SECRET


def get_jwt_expiry_seconds() -> int:
    raw = os.getenv("JWT_EXPIRY_HOURS", "72").strip()
    try:
        hours = float(raw)
    except ValueError:
        hours = 72.0
    return max(60, int(round(hours * 3600)))


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def hash_password(password: str) -> str:
    """Hash password with PBKDF2-HMAC-SHA256 (200k iterations) + 16-byte random salt."""
    salt_hex = secrets.token_hex(16)
    salt_bytes = bytes.fromhex(salt_hex)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_hex}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify plaintext password against stored PBKDF2 hash in constant time."""
    parts = (stored_hash or "").split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt_bytes = bytes.fromhex(parts[2])
        expected_hex = parts[3]
    except ValueError:
        return False

    if iterations <= 0:
        return False

    candidate_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        iterations,
    ).hex()
    return hmac.compare_digest(candidate_digest, expected_hex)


def create_access_token(
    user_id: str,
    email: str,
    name: str,
    *,
    expires_in_seconds: Optional[int] = None,
) -> Tuple[str, int]:
    """Sign a standard HS256 JWT containing user claims and expiration."""
    ttl = (
        int(expires_in_seconds)
        if expires_in_seconds is not None
        else get_jwt_expiry_seconds()
    )
    now_ts = int(time.time())
    exp_ts = now_ts + ttl

    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "email": email,
        "name": name,
        "iat": now_ts,
        "exp": exp_ts,
    }

    header_b64 = _b64url_encode(
        json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")

    sig = hmac.new(
        _get_jwt_secret().encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    token = f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"
    return token, ttl


def decode_access_token(token: str) -> Dict[str, Any]:
    """Verify HS256 signature and expiration; return decoded payload or raise ValueError."""
    parts = (token or "").strip().split(".")
    if len(parts) != 3:
        raise ValueError("Invalid JWT structure.")

    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        provided_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise ValueError("Malformed JWT encoding.") from exc

    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise ValueError("Unsupported JWT algorithm.")
    if not isinstance(payload, dict) or not payload.get("sub"):
        raise ValueError("Missing subject claim in JWT.")

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(
        _get_jwt_secret().encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()

    if not hmac.compare_digest(provided_sig, expected_sig):
        raise ValueError("Invalid JWT signature.")

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or int(exp) <= int(time.time()):
        raise ValueError("JWT token has expired.")

    return payload


def _auth_401(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_optional_current_user(
    authorization: Optional[str] = Header(default=None),
) -> Optional[UserPublic]:
    """Return authenticated UserPublic when Bearer JWT is valid, None if header absent."""
    if authorization is None:
        return None

    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise _auth_401("Invalid Authorization header. Expected Bearer <token>.")

    try:
        claims = decode_access_token(parts[1].strip())
    except ValueError as exc:
        raise _auth_401(str(exc)) from exc

    user = get_user_by_id(str(claims["sub"]))
    if user is None:
        raise _auth_401("User account no longer exists.")
    return user


def require_current_user(
    user: Optional[UserPublic] = Depends(get_optional_current_user),
) -> UserPublic:
    """Require an authenticated user, raising HTTP 401 when unauthenticated."""
    if user is None:
        raise _auth_401("Authentication required.")
    return user
