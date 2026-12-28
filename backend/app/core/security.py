import base64
import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import Any

from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from app.core.config import get_settings


class TokenValidationError(ValueError):
    """Raised when a bearer JWT is malformed, tampered with, or expired."""


class UserRole(StrEnum):
    SUPER_ADMIN = "SUPER_ADMIN"
    HR_ADMIN = "HR_ADMIN"
    BRANCH_MANAGER = "BRANCH_MANAGER"
    DEPT_SUPERVISOR = "DEPT_SUPERVISOR"
    PAYROLL_OFFICER = "PAYROLL_OFFICER"


def hash_password(plain_password: str) -> str:
    salt = os.urandom(16)
    kdf = Scrypt(salt=salt, length=32, n=2**14, r=8, p=1)
    derived = kdf.derive(plain_password.encode("utf-8"))
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        algo, salt_hex, digest_hex = password_hash.split("$", 2)
        if algo != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        kdf = Scrypt(salt=salt, length=32, n=2**14, r=8, p=1)
        kdf.verify(plain_password.encode("utf-8"), expected)
        return True
    except Exception:
        return False


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_access_token(
    subject: str,
    role: str,
    extra: dict[str, Any] | None = None,
    expires_delta_minutes: int | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    ttl = expires_delta_minutes if expires_delta_minutes is not None else settings.jwt_access_token_expire_minutes
    expire = now + timedelta(minutes=ttl)

    header = {"alg": "HS256", "typ": "JWT"}
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    if extra:
        payload.update(extra)

    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(settings.jwt_secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    parts = token.split(".")
    if len(parts) != 3:
        raise TokenValidationError("Malformed JWT structure")

    h_b64, p_b64, sig_b64 = parts
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    expected_sig = hmac.new(settings.jwt_secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()

    try:
        actual_sig = _b64url_decode(sig_b64)
        header = json.loads(_b64url_decode(h_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(p_b64).decode("utf-8"))
    except Exception as exc:
        raise TokenValidationError("Invalid JWT encoding") from exc

    if header.get("alg") != "HS256" or not hmac.compare_digest(actual_sig, expected_sig):
        raise TokenValidationError("Invalid JWT signature")

    exp = payload.get("exp")
    now_ts = int(datetime.now(timezone.utc).timestamp())
    if not isinstance(exp, int) or now_ts >= exp:
        raise TokenValidationError("Expired JWT")

    return payload
