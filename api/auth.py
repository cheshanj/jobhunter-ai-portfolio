"""Authentication helpers for email/password and OAuth-backed browser sessions."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import smtplib
import threading
import time
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import HTTPException, Request, Response, status
import jwt
from jwt import PyJWTError as JWTError

from db.database import (
    auth_session_is_active,
    create_user,
    create_auth_session,
    consume_password_reset_token,
    count_login_methods,
    create_password_reset_token,
    db_connection,
    get_identity,
    get_user_identities,
    get_user_by_email,
    get_user_by_id,
    link_identity,
    record_audit_event,
    revoke_auth_session,
    revoke_user_sessions,
    touch_user_login,
    unlink_identity,
    update_user_password,
    update_user_role,
)

from config import get_settings, settings as _settings

logger = logging.getLogger(__name__)

COOKIE_NAME = _settings.auth_cookie_name
SESSION_SECONDS = _settings.auth_session_seconds
AUTH_API_PREFIX = "/api/v1"
INVALID_CREDENTIALS_MESSAGE = "Invalid email or password."

# Used only when an email has no local account so login failures still perform
# comparable PBKDF2 work and do not disclose account existence by timing.
_DUMMY_PASSWORD_HASH = "pbkdf2_sha256$am9iaHVudGVyLWxvZ2luIQ$Vs345xqFjSmtAUIlWPMftqHhx4T6MDkirjD-dqt2Wp4"

_PROVIDERS: dict[str, dict[str, str]] = {
    "google": {
        "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "userinfo_url": "https://openidconnect.googleapis.com/v1/userinfo",
        "jwks_url": "https://www.googleapis.com/oauth2/v3/certs",
        "issuer": "https://accounts.google.com",
        "scope": "openid email profile",
        "client_id_attr": "google_client_id",
        "client_secret_attr": "google_client_secret",
    },
    "apple": {
        "authorize_url": "https://appleid.apple.com/auth/authorize",
        "token_url": "https://appleid.apple.com/auth/token",
        "userinfo_url": "",
        "jwks_url": "https://appleid.apple.com/auth/keys",
        "issuer": "https://appleid.apple.com",
        "scope": "openid email name",
        "client_id_attr": "apple_client_id",
        "client_secret_attr": "apple_client_secret",
    },
    "microsoft": {
        "authorize_url": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token_url": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "userinfo_url": "https://graph.microsoft.com/oidc/userinfo",
        "jwks_url": "https://login.microsoftonline.com/common/discovery/v2.0/keys",
        "issuer": "https://login.microsoftonline.com/{tenantid}/v2.0",
        "scope": "openid email profile",
        "client_id_attr": "microsoft_client_id",
        "client_secret_attr": "microsoft_client_secret",
    },
    "linkedin": {
        "authorize_url": "https://www.linkedin.com/oauth/v2/authorization",
        "token_url": "https://www.linkedin.com/oauth/v2/accessToken",
        "userinfo_url": "https://api.linkedin.com/v2/userinfo",
        "jwks_url": "https://www.linkedin.com/oauth/openid/jwks",
        "issuer": "https://www.linkedin.com",
        "scope": "openid profile email",
        "client_id_attr": "linkedin_client_id",
        "client_secret_attr": "linkedin_client_secret",
    },
}


class InMemoryRateLimiter:
    """Bounded per-process limiter.

    This deliberately has no cross-worker coordination. Deployments with more than
    one API worker must add an edge/shared-store limit as the effective allowance
    is multiplied by the worker count.
    """

    def __init__(self) -> None:
        self._events: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int, max_keys: int) -> int | None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            events = self._events.setdefault(key, deque())
            self._events.move_to_end(key)
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                return max(1, int(events[0] + window_seconds - now) + 1)
            events.append(now)
            while len(self._events) > max_keys:
                self._events.popitem(last=False)
        return None

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


_AUTH_RATE_LIMITER = InMemoryRateLimiter()


def enforce_auth_rate_limit(request: Request, bucket: str) -> None:
    current_settings = get_settings()
    limits = {
        "register": current_settings.auth_register_rate_limit,
        "login": current_settings.auth_login_rate_limit,
        "password_reset": current_settings.auth_password_reset_rate_limit,
    }
    client_host = request.client.host if request.client else "unknown"
    retry_after = _AUTH_RATE_LIMITER.check(
        f"{bucket}:{client_host}",
        limits[bucket],
        current_settings.auth_rate_limit_window_seconds,
        current_settings.auth_rate_limit_max_keys,
    )
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "rate_limited", "message": "Too many authentication attempts."},
            headers={"Retry-After": str(retry_after)},
        )


def _secret() -> bytes:
    return get_settings().auth_secret_key.encode("utf-8")


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 390000)
    return f"pbkdf2_sha256${_b64url(salt)}${_b64url(digest)}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, salt_b64, digest_b64 = stored.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        salt = _b64url_decode(salt_b64)
        expected = _b64url_decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 390000)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_session_token(user_id: int, jti: str, exp: int | None = None) -> str:
    now = int(time.time())
    expires_at = exp or now + get_settings().auth_session_seconds
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"sub": str(user_id), "iat": now, "exp": expires_at, "jti": jti}
    signing_input = f"{_b64url(json.dumps(header, separators=(',', ':')).encode())}.{_b64url(json.dumps(payload, separators=(',', ':')).encode())}"
    signature = hmac.new(_secret(), signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url(signature)}"


def _decode_verified_session(token: str) -> dict | None:
    try:
        head, body, sig = token.split(".", 2)
        expected = hmac.new(_secret(), f"{head}.{body}".encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(_b64url_decode(sig), expected):
            return None
        payload = json.loads(_b64url_decode(body))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        if not payload.get("jti"):
            return None
        return payload
    except Exception:
        return None


def verify_session_token(token: str) -> int | None:
    payload = _decode_verified_session(token)
    if payload is None:
        return None
    user_id = int(payload["sub"])
    with db_connection() as conn:
        if not auth_session_is_active(conn, user_id, str(payload["jti"])):
            return None
    return user_id


def set_auth_cookie(response: Response, user_id: int) -> None:
    current_settings = get_settings()
    jti = secrets.token_urlsafe(24)
    exp = int(time.time()) + current_settings.auth_session_seconds
    expires_at = datetime.fromtimestamp(exp, tz=timezone.utc).isoformat()
    with db_connection() as conn:
        create_auth_session(conn, user_id, jti, expires_at)
    response.set_cookie(
        COOKIE_NAME,
        create_session_token(user_id, jti, exp),
        max_age=current_settings.auth_session_seconds,
        httponly=True,
        secure=current_settings.auth_cookie_secure,
        samesite=current_settings.auth_cookie_samesite,
        path="/",
    )


def session_jti_from_request(request: Request) -> str | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    payload = _decode_verified_session(token)
    return str(payload["jti"]) if payload else None


def clear_auth_cookie(response: Response, request: Request | None = None) -> None:
    if request is not None:
        jti = session_jti_from_request(request)
        if jti:
            with db_connection() as conn:
                revoke_auth_session(conn, jti)
    current_settings = get_settings()
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        secure=current_settings.auth_cookie_secure,
        httponly=True,
        samesite=current_settings.auth_cookie_samesite,
    )


def _origin(value: str) -> str | None:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def enforce_cookie_origin(request: Request) -> None:
    """Reject cross-origin cookie-authenticated mutations.

    Browsers send Origin (or Referer) on cross-site mutations. Headerless requests
    remain valid for non-browser API clients and existing same-origin test clients.
    """
    if request.method.upper() in {"GET", "HEAD", "OPTIONS", "TRACE"}:
        return
    if COOKIE_NAME not in request.cookies:
        return
    supplied = request.headers.get("origin") or request.headers.get("referer")
    if not supplied:
        return
    supplied_origin = _origin(supplied)
    current_settings = get_settings()
    allowed = {
        candidate
        for candidate in (
            _origin(str(request.base_url)),
            _origin(current_settings.auth_base_url),
            *(_origin(item.strip()) for item in current_settings.cors_allow_origins.split(",")),
        )
        if candidate
    }
    if supplied_origin not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "csrf_origin", "message": "Cross-origin request rejected."},
        )


def user_id_from_request(request: Request) -> int | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    return verify_session_token(token)


def require_recent_auth(request: Request) -> None:
    """Require a recently issued session before a destructive account action."""
    token = request.cookies.get(COOKIE_NAME)
    payload = _decode_verified_session(token) if token else None
    issued_at = int(payload.get("iat", 0)) if payload else 0
    if issued_at < int(time.time()) - get_settings().auth_sensitive_reauth_seconds:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "recent_auth_required",
                "message": "Sign in again before deleting your account.",
            },
        )


def get_current_user_id(request: Request) -> int:
    user_id = user_id_from_request(request)
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    with db_connection() as conn:
        user = get_user_by_id(conn, user_id)
        if user is None or not _email_access_allowed(user.get("email")):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    return user_id


def get_current_user(request: Request) -> dict:
    user_id = get_current_user_id(request)
    with db_connection() as conn:
        user = get_user_by_id(conn, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    return user


def register_email_user(email: str, password: str) -> dict:
    email = email.strip().lower()
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        raise ValueError("A valid email address is required.")
    if not _email_access_allowed(email):
        raise ValueError("Registration is not available for this email address.")
    with db_connection() as conn:
        if get_user_by_email(conn, email):
            raise ValueError("An account with that email already exists.")
        user_id = create_user(conn, email=email, password_hash=hash_password(password), display_name=email.split("@")[0])
        if email in _admin_emails():
            update_user_role(conn, user_id, "admin")
        link_identity(
            conn,
            user_id=user_id,
            provider="email",
            provider_subject=email,
            email=email,
            email_verified=True,
        )
        return get_user_by_id(conn, user_id)


def _admin_emails() -> set[str]:
    raw = get_settings().admin_emails
    emails = {item.strip().lower() for item in raw.split(",") if item.strip()}
    owner = get_settings().private_owner_email
    if owner:
        emails.add(owner)
    return emails


def _email_access_allowed(email: str | None) -> bool:
    """Return whether an email may access this deployment.

    An unset owner keeps local development behavior unchanged. Private hosted
    deployments set PRIVATE_OWNER_EMAIL to enforce the single-user boundary.
    """
    owner = get_settings().private_owner_email
    return owner is None or (email or "").strip().lower() == owner


def authenticate_email_user(email: str, password: str) -> dict | None:
    """Return user dict on success, None on any auth failure (no account or wrong password)."""
    with db_connection() as conn:
        user = get_user_by_email(conn, email)
        password_hash = user.get("password_hash") if user else _DUMMY_PASSWORD_HASH
        password_ok = verify_password(password, password_hash)
        if not user or not password_ok or not _email_access_allowed(user.get("email")):
            return None
        touch_user_login(conn, int(user["id"]))
        return get_user_by_id(conn, int(user["id"]))


def change_user_password(user_id: int, current_password: str, new_password: str) -> None:
    with db_connection() as conn:
        user = get_user_by_id(conn, user_id)
        if not user or not verify_password(current_password, user.get("password_hash")):
            raise ValueError("Current password is incorrect.")
        update_user_password(conn, user_id, hash_password(new_password))
        revoke_user_sessions(conn, user_id)
        record_audit_event(
            conn,
            user_id=user_id,
            event_type="password_changed",
            entity_type="user",
            entity_id=str(user_id),
            summary="Password changed",
        )


def _smtp_configured() -> bool:
    current_settings = get_settings()
    return bool(current_settings.smtp_host and current_settings.smtp_from)


def _send_reset_email(email: str, token: str) -> None:
    if not _smtp_configured():
        return
    current_settings = get_settings()
    reset_url = f"{current_settings.auth_base_url.rstrip('/')}/reset-password?token={token}"
    msg = EmailMessage()
    msg["Subject"] = "JobHunter AI password reset"
    msg["From"] = current_settings.smtp_from or ""
    msg["To"] = email
    msg.set_content(
        "Use this link to reset your JobHunter AI password:\n\n"
        f"{reset_url}\n\n"
        "This link expires in 1 hour. If you did not request it, ignore this email."
    )
    with smtplib.SMTP(current_settings.smtp_host or "", current_settings.smtp_port, timeout=20) as smtp:
        if current_settings.smtp_use_tls:
            smtp.starttls()
        if current_settings.smtp_username and current_settings.smtp_password:
            smtp.login(current_settings.smtp_username, current_settings.smtp_password)
        smtp.send_message(msg)


def create_reset_token(email: str) -> str | None:
    normalized_email = email.strip().lower()
    if not _email_access_allowed(normalized_email):
        return None
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    with db_connection() as conn:
        user = get_user_by_email(conn, normalized_email)
        if user:
            create_password_reset_token(conn, int(user["id"]), token_hash, expires_at)
            record_audit_event(
                conn,
                user_id=int(user["id"]),
                event_type="password_reset_requested",
                entity_type="user",
                entity_id=str(user["id"]),
                summary="Password reset requested",
            )
            try:
                _send_reset_email(str(user["email"]), token)
            except Exception as exc:
                # The public endpoint must not reveal account existence or SMTP
                # health through a different status/envelope.
                logger.warning(
                    "Password reset email delivery failed (%s)", type(exc).__name__
                )
            return token
    return None


def reset_password_with_token(token: str, new_password: str) -> bool:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with db_connection() as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            user_id = consume_password_reset_token(conn, token_hash, commit=False)
            if user_id is None:
                conn.rollback()
                return False
            update_user_password(
                conn, user_id, hash_password(new_password), commit=False
            )
            revoke_user_sessions(conn, user_id, commit=False)
            record_audit_event(
                conn,
                user_id=user_id,
                event_type="password_reset_completed",
                entity_type="user",
                entity_id=str(user_id),
                summary="Password reset completed",
                commit=False,
            )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise


def linked_providers(user_id: int) -> list[dict]:
    with db_connection() as conn:
        return get_user_identities(conn, user_id)


def disconnect_provider(user_id: int, provider: str) -> bool:
    with db_connection() as conn:
        identities = get_user_identities(conn, user_id)
        if not any(i["provider"] == provider for i in identities):
            return False
        if count_login_methods(conn, user_id) <= 1:
            raise ValueError("Cannot disconnect your last sign-in method. Add a password or another provider first.")
        ok = unlink_identity(conn, user_id, provider)
        if ok:
            record_audit_event(
                conn,
                user_id=user_id,
                event_type="identity_unlinked",
                entity_type="user_identity",
                entity_id=provider,
                summary=f"Unlinked {provider}",
            )
        return ok


def public_user(user: dict) -> dict:
    return {
        "id": user.get("id"),
        "email": user.get("email"),
        "display_name": user.get("display_name"),
        "avatar_url": user.get("avatar_url"),
        "role": user.get("role", "user"),
        "created_at": user.get("created_at"),
        "last_login_at": user.get("last_login_at"),
    }


def provider_config(provider: str) -> dict[str, str]:
    if provider not in _PROVIDERS:
        raise HTTPException(status_code=404, detail=f"Unknown auth provider '{provider}'.")
    cfg = _PROVIDERS[provider]
    current_settings = get_settings()
    client_id = getattr(current_settings, cfg["client_id_attr"])
    client_secret = getattr(current_settings, cfg["client_secret_attr"])
    if not client_id or not client_secret:
        raise HTTPException(status_code=409, detail=f"{provider} OAuth is not configured.")
    return {**cfg, "client_id": client_id, "client_secret": client_secret}


def auth_base_url(request: Request) -> str:
    configured = get_settings().auth_base_url
    if configured and configured != "http://localhost:8000":
        return configured.rstrip("/")
    return str(request.base_url).rstrip("/")


def oauth_login_url(request: Request, provider: str) -> tuple[str, str]:
    cfg = provider_config(provider)
    state = secrets.token_urlsafe(24)
    redirect_uri = f"{auth_base_url(request)}{AUTH_API_PREFIX}/auth/{provider}/callback"
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": cfg["scope"],
        "state": state,
        "nonce": _oauth_nonce(state),
    }
    if provider in {"google", "apple", "microsoft"}:
        params["response_mode"] = "query"
    return f"{cfg['authorize_url']}?{urlencode(params)}", state


def _oauth_nonce(state: str) -> str:
    return _b64url(hmac.new(_secret(), f"oauth-nonce:{state}".encode(), hashlib.sha256).digest())


def _token_issuer(provider: str, id_token: str) -> str:
    """Select an allowed issuer, then pass it into cryptographic verification."""
    try:
        issuer = str(jwt.decode(id_token, options={"verify_signature": False}).get("iss") or "")
    except JWTError as exc:
        raise HTTPException(status_code=400, detail=f"{provider} returned an invalid ID token.") from exc
    expected = _PROVIDERS[provider]["issuer"]
    if provider == "google" and issuer in {"accounts.google.com", expected}:
        return issuer
    if provider == "microsoft":
        prefix = "https://login.microsoftonline.com/"
        suffix = "/v2.0"
        tenant = issuer[len(prefix):-len(suffix)] if issuer.startswith(prefix) and issuer.endswith(suffix) else ""
        if tenant and "/" not in tenant:
            return issuer
    if issuer == expected:
        return issuer
    raise HTTPException(status_code=400, detail=f"{provider} returned an invalid ID token issuer.")


async def _verified_id_token(
    client: httpx.AsyncClient,
    provider: str,
    cfg: dict[str, str],
    id_token: str,
    expected_nonce: str,
    access_token: str | None = None,
) -> dict[str, Any]:
    validation_stage = "jwks"
    try:
        jwks_resp = await client.get(cfg["jwks_url"])
        jwks_resp.raise_for_status()
        jwks = jwks_resp.json()
        validation_stage = "header"
        header = jwt.get_unverified_header(id_token)
        if header.get("alg") != "RS256" or not header.get("kid"):
            raise JWTError("ID token header is missing an allowed algorithm or key id.")
        matching_keys = [
            key for key in jwks.get("keys", []) if key.get("kid") == header["kid"]
        ]
        if len(matching_keys) != 1:
            raise JWTError("ID token signing key was not found.")
        key = matching_keys[0]
        if (key.get("kty") != "RSA" or key.get("alg", "RS256") != "RS256"
                or key.get("use", "sig") != "sig"):
            raise JWTError("Signing key is not eligible for RS256.")
        validation_stage = "claims"
        claims = jwt.decode(
            id_token,
            jwt.PyJWK.from_dict(key, algorithm="RS256").key,
            algorithms=["RS256"],
            audience=cfg["client_id"],
            issuer=_token_issuer(provider, id_token),
            options={"require": ["iss", "aud", "exp", "iat", "sub"]},
        )
        if "at_hash" in claims:
            if not access_token or not isinstance(claims["at_hash"], str):
                raise JWTError("Missing access token or invalid at_hash.")
            digest = jwt.get_algorithm_by_name("RS256").compute_hash_digest(access_token.encode("ascii"))
            if not hmac.compare_digest(_b64url(digest[:len(digest) // 2]), claims["at_hash"]):
                raise JWTError("Access token does not match ID token.")
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError, TypeError, JWTError) as exc:
        logger.warning(
            "%s ID token validation failed during %s (%s)",
            provider,
            validation_stage,
            type(exc).__name__,
        )
        raise HTTPException(status_code=400, detail=f"{provider} ID token validation failed.") from exc
    nonce = str(claims.get("nonce") or "")
    if not nonce or not hmac.compare_digest(nonce, expected_nonce):
        raise HTTPException(status_code=400, detail=f"{provider} ID token nonce validation failed.")
    return dict(claims)


async def complete_oauth(provider: str, request: Request) -> dict:
    cfg = provider_config(provider)
    code = request.query_params.get("code")
    if not code:
        raise HTTPException(status_code=400, detail="OAuth callback missing code.")

    redirect_uri = f"{auth_base_url(request)}{AUTH_API_PREFIX}/auth/{provider}/callback"
    async with httpx.AsyncClient(timeout=20) as client:
        token_resp = await client.post(
            cfg["token_url"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": cfg["client_id"],
                "client_secret": cfg["client_secret"],
            },
            headers={"Accept": "application/json"},
        )
        if token_resp.status_code >= 400:
            raise HTTPException(status_code=400, detail=f"{provider} token exchange failed.")
        token_data = token_resp.json()
        state = request.query_params.get("state") or ""
        expected_nonce = _oauth_nonce(state)
        id_token = token_data.get("id_token")
        claims: dict[str, Any] = {}
        if id_token:
            claims = await _verified_id_token(
                client,
                provider,
                cfg,
                str(id_token),
                expected_nonce,
                access_token=str(token_data.get("access_token") or "") or None,
            )
        if cfg.get("userinfo_url") and token_data.get("access_token"):
            user_resp = await client.get(
                cfg["userinfo_url"],
                headers={"Authorization": f"Bearer {token_data['access_token']}"},
            )
            if user_resp.status_code < 400:
                userinfo = user_resp.json()
                if claims.get("sub") and userinfo.get("sub") != claims.get("sub"):
                    raise HTTPException(status_code=400, detail=f"{provider} identity claims did not match.")
                claims = {**claims, **userinfo}
        if not claims:
            raise HTTPException(status_code=400, detail=f"{provider} did not return verifiable identity claims.")

    subject = str(claims.get("sub") or claims.get("id") or "")
    email = (claims.get("email") or "").strip().lower()
    email_verified = bool(claims.get("email_verified") in {True, "true", "1", 1})
    if not subject:
        raise HTTPException(status_code=400, detail=f"{provider} did not return a stable subject.")
    if not email:
        raise HTTPException(status_code=400, detail=f"{provider} did not return an email address.")
    if not _email_access_allowed(email):
        raise HTTPException(status_code=403, detail="This account is not allowed to access this deployment.")

    with db_connection() as conn:
        identity = get_identity(conn, provider, subject)
        if identity:
            user_id = int(identity["user_id"])
        else:
            existing = get_user_by_email(conn, email) if email_verified else None
            user_id = int(existing["id"]) if existing else create_user(
                conn,
                email=email,
                display_name=claims.get("name") or email.split("@")[0],
                avatar_url=claims.get("picture"),
            )
            if not existing and email in _admin_emails():
                update_user_role(conn, user_id, "admin")
            link_identity(
                conn,
                user_id=user_id,
                provider=provider,
                provider_subject=subject,
                email=email,
                email_verified=email_verified,
            )
        resolved_user = get_user_by_id(conn, user_id)
        if resolved_user is None or not _email_access_allowed(resolved_user.get("email")):
            raise HTTPException(
                status_code=403,
                detail="This account is not allowed to access this deployment.",
            )
        touch_user_login(conn, user_id)
        return get_user_by_id(conn, user_id)
