import asyncio
import base64
import hashlib
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient
import jwt
from pydantic import ValidationError
from starlette.requests import Request

import api.auth as auth
from api.main import app
from api.routers import auth as auth_router
from config import Settings
from db import database as db


def _request(path: str = "/", query: bytes = b"") -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
            "path": path,
            "query_string": query,
            "headers": [],
        }
    )


def test_samesite_none_requires_secure_cookie(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "none")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "false")

    with pytest.raises(ValidationError, match="requires AUTH_COOKIE_SECURE"):
        Settings(_env_file=None)


def test_rate_limiter_is_bounded_and_per_process():
    first = auth.InMemoryRateLimiter()
    second_worker = auth.InMemoryRateLimiter()

    assert first.check("login:client", 1, 60, 100) is None
    assert first.check("login:client", 1, 60, 100) is not None
    # Separate worker memory has a separate allowance; edge/shared limiting is
    # required when deploying multiple workers.
    assert second_worker.check("login:client", 1, 60, 100) is None

    for index in range(150):
        first.check(f"register:{index}", 1, 60, 100)
    assert len(first._events) == 100


def test_login_rate_limit_returns_retry_after(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "auth-rate.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    monkeypatch.setenv("AUTH_LOGIN_RATE_LIMIT", "1")
    db.init_db()
    auth._AUTH_RATE_LIMITER.clear()
    client = TestClient(app)

    first = client.post("/api/v1/auth/login", json={"email": "none@example.com", "password": "wrong-pass"})
    second = client.post("/api/v1/auth/login", json={"email": "none@example.com", "password": "wrong-pass"})

    assert first.status_code == 401
    assert second.status_code == 429
    assert int(second.headers["retry-after"]) >= 1
    auth._AUTH_RATE_LIMITER.clear()


def test_cookie_authenticated_mutation_rejects_cross_origin(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "csrf.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    db.init_db()
    auth._AUTH_RATE_LIMITER.clear()
    client = TestClient(app)
    assert client.post(
        "/api/v1/auth/register",
        json={"email": "csrf@example.com", "password": "very-secret"},
    ).status_code == 200

    rejected = client.post("/api/v1/auth/logout", headers={"Origin": "https://attacker.example"})
    assert rejected.status_code == 403
    assert rejected.headers["x-error-code"] == "csrf_origin"
    assert client.get("/api/v1/auth/me").status_code == 200

    allowed = client.post("/api/v1/auth/logout", headers={"Origin": "http://testserver"})
    assert allowed.status_code == 200


def test_non_auth_mutation_rejects_cross_origin(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "global-csrf.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    db.init_db()
    client = TestClient(app)
    assert client.post(
        "/api/v1/auth/register",
        json={"email": "global-csrf@example.com", "password": "very-secret"},
    ).status_code == 200

    rejected = client.post(
        "/api/v1/jobs/999/save",
        headers={"Origin": "https://attacker.example"},
    )
    assert rejected.status_code == 403
    assert rejected.headers["x-error-code"] == "csrf_origin"


def test_account_delete_maps_last_admin_guard(tmp_path, monkeypatch):
    app.dependency_overrides.pop(auth.get_current_user_id, None)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "last-admin.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    monkeypatch.setenv("ADMIN_EMAILS", "only-admin@example.com")
    db.init_db()
    client = TestClient(app)
    registered = client.post(
        "/api/v1/auth/register",
        json={"email": "only-admin@example.com", "password": "very-secret"},
    )
    assert registered.status_code == 200
    assert registered.json()["role"] == "admin"

    deleted = client.request("DELETE", "/api/v1/auth/account", json={"confirm": "DELETE"})
    assert deleted.status_code == 409
    assert deleted.headers["x-error-code"] == "last_admin"


def test_destructive_action_requires_recent_session(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    monkeypatch.setenv("AUTH_SENSITIVE_REAUTH_SECONDS", "30")
    monkeypatch.setattr(
        auth,
        "_decode_verified_session",
        lambda token: {"iat": int(time.time()) - 31},
    )
    request = _request()
    request._cookies = {auth.COOKIE_NAME: "session"}

    with pytest.raises(HTTPException, match="Sign in again"):
        auth.require_recent_auth(request)


def test_oauth_login_includes_nonce(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "client-secret")

    url, state = auth.oauth_login_url(_request(), "google")
    params = parse_qs(urlsplit(url).query)

    assert params["nonce"] == [auth._oauth_nonce(state)]


class _JwksResponse:
    def __init__(self, payload: dict):
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self.payload


class _JwksClient:
    def __init__(self, payload: dict):
        self.payload = payload

    async def get(self, url: str) -> _JwksResponse:
        return _JwksResponse(self.payload)


def _signed_google_token(
    *,
    audience: str = "client-id",
    issuer: str = "https://accounts.google.com",
    nonce: str = "nonce",
    expires: int | None = None,
    access_token: str | None = None,
):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public_jwk = jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    public_jwk["kid"] = "test-key"
    now = int(time.time())
    claims = {
        "iss": issuer,
        "aud": audience,
        "sub": "provider-user",
        "email": "user@example.com",
        "iat": now,
        "exp": expires if expires is not None else now + 300,
        "nonce": nonce,
    }
    if access_token:
        digest = hashlib.sha256(access_token.encode()).digest()
        claims["at_hash"] = base64.urlsafe_b64encode(digest[: len(digest) // 2]).rstrip(b"=").decode()
    token = jwt.encode(
        claims,
        private_pem,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )
    return token, {"keys": [public_jwk]}


def test_id_token_validation_rejects_audience_expiry_and_nonce(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    cfg = {**auth._PROVIDERS["google"], "client_id": "client-id"}

    valid, valid_keys = _signed_google_token()
    claims = asyncio.run(auth._verified_id_token(_JwksClient(valid_keys), "google", cfg, valid, "nonce"))
    assert claims["sub"] == "provider-user"

    wrong_audience, keys = _signed_google_token(audience="other-client")
    with pytest.raises(HTTPException, match="validation failed"):
        asyncio.run(auth._verified_id_token(_JwksClient(keys), "google", cfg, wrong_audience, "nonce"))

    expired, keys = _signed_google_token(expires=int(time.time()) - 1)
    with pytest.raises(HTTPException, match="validation failed"):
        asyncio.run(auth._verified_id_token(_JwksClient(keys), "google", cfg, expired, "nonce"))

    wrong_issuer, keys = _signed_google_token(issuer="https://attacker.example")
    with pytest.raises(HTTPException, match="invalid ID token issuer"):
        asyncio.run(auth._verified_id_token(_JwksClient(keys), "google", cfg, wrong_issuer, "nonce"))

    with pytest.raises(HTTPException, match="nonce validation failed"):
        asyncio.run(auth._verified_id_token(_JwksClient(valid_keys), "google", cfg, valid, "other-nonce"))

    unknown_kid_keys = {"keys": [{**valid_keys["keys"][0], "kid": "other-key"}]}
    with pytest.raises(HTTPException, match="validation failed"):
        asyncio.run(auth._verified_id_token(_JwksClient(unknown_kid_keys), "google", cfg, valid, "nonce"))

    _, unrelated_keys = _signed_google_token()
    with pytest.raises(HTTPException, match="validation failed"):
        asyncio.run(auth._verified_id_token(_JwksClient(unrelated_keys), "google", cfg, valid, "nonce"))


def test_google_id_token_at_hash_is_verified_with_exchanged_access_token(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    cfg = {**auth._PROVIDERS["google"], "client_id": "client-id"}
    access_token = "exchanged-access-token"
    token, keys = _signed_google_token(access_token=access_token)

    claims = asyncio.run(
        auth._verified_id_token(
            _JwksClient(keys),
            "google",
            cfg,
            token,
            "nonce",
            access_token=access_token,
        )
    )
    assert claims["sub"] == "provider-user"

    with pytest.raises(HTTPException, match="validation failed"):
        asyncio.run(
            auth._verified_id_token(
                _JwksClient(keys),
                "google",
                cfg,
                token,
                "nonce",
                access_token="wrong-access-token",
            )
        )


def test_oauth_callback_redirects_invalid_state_to_recovery_page(monkeypatch):
    monkeypatch.setenv("AUTH_SUCCESS_REDIRECT", "/")
    client = TestClient(app)

    response = client.get(
        "/api/v1/auth/google/callback?state=unexpected&code=code",
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/?oauth_error=session_expired&provider=google"
    assert "oauth_state_google=" in response.headers["set-cookie"]


def test_oauth_callback_redirects_verification_failure_to_recovery_page(monkeypatch):
    monkeypatch.setenv("AUTH_SUCCESS_REDIRECT", "/")

    async def fail_oauth(provider: str, request: Request):
        raise HTTPException(status_code=400, detail=f"{provider} ID token validation failed.")

    monkeypatch.setattr(auth_router, "complete_oauth", fail_oauth)
    client = TestClient(app)
    client.cookies.set("oauth_state_google", "expected")

    response = client.get(
        "/api/v1/auth/google/callback?state=expected&code=code",
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/?oauth_error=id_token_invalid&provider=google"
    assert "oauth_state_google=" in response.headers["set-cookie"]

def test_oidc_rejects_wrong_key_usage_and_missing_access_token(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    cfg = {**auth._PROVIDERS["google"], "client_id": "client-id"}
    token, keys = _signed_google_token(access_token="sample-access-token")
    with pytest.raises(HTTPException, match="validation failed"):
        asyncio.run(auth._verified_id_token(_JwksClient(keys), "google", cfg, token, "nonce"))
    keys["keys"][0]["use"] = "enc"
    with pytest.raises(HTTPException, match="validation failed"):
        asyncio.run(auth._verified_id_token(
            _JwksClient(keys), "google", cfg, token, "nonce", access_token="sample-access-token"
        ))
