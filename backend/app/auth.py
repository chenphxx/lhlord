"""Administrator authentication and environment-backed account synchronization."""

from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import AdminAccount


PASSWORD_ITERATIONS = 390_000
ADMIN_ACCOUNT_ID = 1

public_router = APIRouter(prefix="/api")
bearer_scheme = HTTPBearer(auto_error=False)


class LoginRequest(BaseModel):
    """Administrator login credentials."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class AdminIdentity(BaseModel):
    """Authenticated administrator identity."""

    id: int
    username: str


class LoginResponse(BaseModel):
    """Successful login response."""

    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: AdminIdentity


def _b64_encode(value: bytes) -> str:
    """
    @brief Encode bytes without padding for token transport

    @return URL-safe encoded text
    """

    return urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64_decode(value: str) -> bytes:
    """
    @brief Decode URL-safe base64 text

    @return Decoded bytes
    """

    padding = "=" * (-len(value) % 4)
    return urlsafe_b64decode(value + padding)


def hash_password(password: str) -> str:
    """
    @brief Hash a password with PBKDF2-HMAC-SHA256

    @return Portable password hash
    """

    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS
    )
    return (
        f"pbkdf2_sha256${PASSWORD_ITERATIONS}"
        f"${_b64_encode(salt)}${_b64_encode(digest)}"
    )


def verify_password(
    password: str,
    password_hash: str
) -> bool:
    """
    @brief Verify a password against its stored hash

    @return True when the password matches
    """

    try:
        algorithm, iterations, salt_text, digest_text = password_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        salt = _b64_decode(salt_text)
        expected_digest = _b64_decode(digest_text)
        actual_digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            int(iterations)
        )
    except (TypeError, ValueError):
        return False
    return secrets.compare_digest(
        actual_digest,
        expected_digest
    )


def _auth_secret() -> bytes:
    """
    @brief Return the configured signing secret

    @return Signing secret bytes
    """

    if (
        len(settings.auth_secret_key) < 32
        or settings.auth_secret_key == "CHANGE_ME"
    ):
        raise RuntimeError(
            "AUTH_SECRET_KEY 必须配置为至少 32 个字符的随机字符串"
        )
    return settings.auth_secret_key.encode("utf-8")


def _password_fingerprint(password_hash: str) -> str:
    """
    @brief Derive a non-secret token invalidation fingerprint

    @return Short password-hash fingerprint
    """

    return hashlib.sha256(
        password_hash.encode("utf-8")
    ).hexdigest()[:20]


def create_access_token(admin: AdminAccount) -> tuple[str, datetime]:
    """
    @brief Create a signed administrator access token

    @return Token text and expiration timestamp
    """

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(
        hours=max(1, settings.auth_token_ttl_hours)
    )
    payload = {
        "sub": str(admin.id),
        "username": admin.username,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "fp": _password_fingerprint(admin.password_hash)
    }
    payload_bytes = json.dumps(
        payload,
        separators=(",", ":"),
        ensure_ascii=False
    ).encode("utf-8")
    payload_text = _b64_encode(payload_bytes)
    signature = hmac.new(
        _auth_secret(),
        payload_text.encode("ascii"),
        hashlib.sha256
    ).digest()
    return (
        f"{payload_text}.{_b64_encode(signature)}",
        expires_at
    )


def decode_access_token(token: str) -> dict[str, object]:
    """
    @brief Verify an access token and return its payload

    @return Decoded token payload
    """

    try:
        payload_text, signature_text = token.split(".", 1)
        supplied_signature = _b64_decode(signature_text)
        expected_signature = hmac.new(
            _auth_secret(),
            payload_text.encode("ascii"),
            hashlib.sha256
        ).digest()
        if not hmac.compare_digest(
            supplied_signature,
            expected_signature
        ):
            raise ValueError("invalid signature")
        payload = json.loads(
            _b64_decode(payload_text).decode("utf-8")
        )
        if not isinstance(payload, dict):
            raise ValueError("invalid payload")
        if int(payload.get("exp", 0)) <= int(time.time()):
            raise ValueError("expired")
        return payload
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录状态无效或已过期，请重新登录",
            headers={
                "WWW-Authenticate": "Bearer"
            }
        ) from error


def sync_admin_account(session: Session) -> AdminAccount:
    """
    @brief Synchronize the configured administrator into the database

    @return The persisted administrator account
    """

    username = settings.admin_username.strip()
    password = settings.admin_password
    if (
        not username
        or not password
        or password == "CHANGE_ME"
    ):
        raise RuntimeError(
            "ADMIN_USERNAME 和 ADMIN_PASSWORD 必须在 .env 中配置"
        )
    _auth_secret()

    admin = session.get(AdminAccount, ADMIN_ACCOUNT_ID)
    if admin is None:
        admin = AdminAccount(
            id=ADMIN_ACCOUNT_ID,
            username=username,
            password_hash=hash_password(password)
        )
        session.add(admin)
    else:
        admin.username = username
        if not verify_password(password, admin.password_hash):
            admin.password_hash = hash_password(password)
    session.commit()
    session.refresh(admin)
    return admin


def authenticate_admin(
    session: Session,
    username: str,
    password: str
) -> AdminAccount | None:
    """
    @brief Verify administrator login credentials

    @return Matching administrator or None
    """

    admin = session.get(AdminAccount, ADMIN_ACCOUNT_ID)
    if admin is None or admin.username != username:
        return None
    if not verify_password(password, admin.password_hash):
        return None
    return admin


async def require_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: Session = Depends(get_db)
) -> AdminIdentity:
    """
    @brief Require a valid administrator bearer token

    @return Authenticated administrator identity
    """

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="请先登录",
            headers={
                "WWW-Authenticate": "Bearer"
            }
        )

    payload = decode_access_token(credentials.credentials)
    admin = session.get(AdminAccount, ADMIN_ACCOUNT_ID)
    if (
        admin is None
        or payload.get("username") != admin.username
        or payload.get("fp") != _password_fingerprint(admin.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录状态已失效，请重新登录",
            headers={
                "WWW-Authenticate": "Bearer"
            }
        )
    return AdminIdentity(
        id=admin.id,
        username=admin.username
    )


@public_router.get("/health")
def health_check(
    session: Session = Depends(get_db)
) -> dict[str, str]:
    """
    @brief Verify API and database availability without authentication

    @return Health status
    """

    session.execute(select(1))
    return {"status": "ok"}


@public_router.post(
    "/auth/login",
    response_model=LoginResponse
)
def login(
    payload: LoginRequest,
    session: Session = Depends(get_db)
) -> LoginResponse:
    """
    @brief Authenticate the configured administrator

    @return Access token response
    """

    admin = authenticate_admin(
        session=session,
        username=payload.username.strip(),
        password=payload.password
    )
    if admin is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="账号或密码错误",
            headers={
                "WWW-Authenticate": "Bearer"
            }
        )

    token, expires_at = create_access_token(admin)
    return LoginResponse(
        access_token=token,
        expires_at=expires_at,
        user=AdminIdentity(
            id=admin.id,
            username=admin.username
        )
    )


@public_router.get(
    "/auth/me",
    response_model=AdminIdentity
)
def current_admin(
    identity: AdminIdentity = Depends(require_admin)
) -> AdminIdentity:
    """
    @brief Return the current authenticated administrator

    @return Administrator identity
    """

    return identity
