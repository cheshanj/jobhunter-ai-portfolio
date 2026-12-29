from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from api.auth import get_current_user_id
from api.main import app
from db import database as db


class _ConnCtx:
    def __enter__(self):
        return object()

    def __exit__(self, exc_type, exc, tb):
        return False


def test_protected_route_requires_auth():
    app.dependency_overrides.pop(get_current_user_id, None)
    client = TestClient(app)

    resp = client.get("/api/jobs/stats")

    assert resp.status_code == 401


def test_email_register_login_me_logout(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "auth.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    db.init_db()
    client = TestClient(app)

    registered = client.post(
        "/api/auth/register",
        json={"email": "person@example.com", "password": "very-secret"},
    )
    assert registered.status_code == 200
    assert registered.json()["email"] == "person@example.com"

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "person@example.com"

    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    login = client.post(
        "/api/auth/login",
        json={"email": "person@example.com", "password": "very-secret"},
    )
    assert login.status_code == 200


def test_login_failure_does_not_enumerate_accounts(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "login-enumeration.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    db.init_db()

    setup_client = TestClient(app)
    assert setup_client.post(
        "/api/v1/auth/register",
        json={"email": "known@example.com", "password": "very-secret"},
    ).status_code == 200

    client = TestClient(app)
    wrong_password = client.post(
        "/api/v1/auth/login",
        json={"email": "known@example.com", "password": "wrong-secret"},
    )
    missing_account = client.post(
        "/api/v1/auth/login",
        json={"email": "missing@example.com", "password": "wrong-secret"},
    )

    assert wrong_password.status_code == missing_account.status_code == 401
    assert wrong_password.headers["x-error-code"] == missing_account.headers["x-error-code"] == "invalid_credentials"
    assert wrong_password.json() == missing_account.json() == {
        "error": {
            "code": "invalid_credentials",
            "message": "Invalid email or password.",
        }
    }


def test_missing_account_login_still_runs_password_verification(monkeypatch):
    import api.auth as auth

    seen_hashes = []
    monkeypatch.setattr(auth, "db_connection", lambda: _ConnCtx())
    monkeypatch.setattr(auth, "get_user_by_email", lambda conn, email: None)
    monkeypatch.setattr(auth, "verify_password", lambda password, stored: seen_hashes.append(stored) or False)

    assert auth.authenticate_email_user("missing@example.com", "wrong-secret") is None
    assert seen_hashes == [auth._DUMMY_PASSWORD_HASH]


def test_password_reset_token_changes_password_and_revokes_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "reset.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    monkeypatch.setenv("AUTH_EXPOSE_RESET_TOKEN", "true")
    db.init_db()
    client = TestClient(app)

    assert client.post(
        "/api/auth/register",
        json={"email": "reset@example.com", "password": "very-secret"},
    ).status_code == 200
    assert client.get("/api/auth/me").status_code == 200

    reset = client.post("/api/auth/password/reset/request", json={"email": "reset@example.com"})
    assert reset.status_code == 200
    token = reset.json()["reset_token"]

    confirm = client.post(
        "/api/auth/password/reset/confirm",
        json={"token": token, "new_password": "new-secret"},
    )
    assert confirm.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    login = client.post(
        "/api/auth/login",
        json={"email": "reset@example.com", "password": "new-secret"},
    )
    assert login.status_code == 200


def test_auth_status_returns_null_instead_of_401_for_signed_out_browser():
    client = TestClient(app)

    response = client.get("/api/v1/auth/status")

    assert response.status_code == 200
    assert response.json() == {"authenticated": False, "user": None}


def test_private_owner_email_enforces_single_user_access(tmp_path, monkeypatch):
    app.dependency_overrides.pop(get_current_user_id, None)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "private-owner.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    monkeypatch.setenv("PRIVATE_OWNER_EMAIL", "owner@example.com")
    monkeypatch.setenv("ADMIN_EMAILS", "")
    db.init_db()
    client = TestClient(app)

    rejected = client.post(
        "/api/v1/auth/register",
        json={"email": "outsider@example.com", "password": "very-secret"},
    )
    assert rejected.status_code == 422

    owner = client.post(
        "/api/v1/auth/register",
        json={"email": "OWNER@example.com", "password": "very-secret"},
    )
    assert owner.status_code == 200
    assert owner.json()["email"] == "owner@example.com"
    assert owner.json()["role"] == "admin"


def test_private_owner_change_invalidates_existing_session(tmp_path, monkeypatch):
    app.dependency_overrides.pop(get_current_user_id, None)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "private-session.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    monkeypatch.setenv("PRIVATE_OWNER_EMAIL", "")
    db.init_db()
    client = TestClient(app)
    assert client.post(
        "/api/v1/auth/register",
        json={"email": "old-owner@example.com", "password": "very-secret"},
    ).status_code == 200

    monkeypatch.setenv("PRIVATE_OWNER_EMAIL", "new-owner@example.com")
    assert client.get("/api/v1/auth/me").status_code == 401


def test_password_reset_token_is_claimed_once_under_concurrency(tmp_path, monkeypatch):
    import api.auth as auth

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "reset-concurrent.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    db.init_db()
    client = TestClient(app)
    assert client.post(
        "/api/v1/auth/register",
        json={"email": "race@example.com", "password": "very-secret"},
    ).status_code == 200
    token = auth.create_reset_token("race@example.com")
    assert token is not None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda password: auth.reset_password_with_token(token, password),
                ("new-secret-one", "new-secret-two"),
            )
        )

    assert sorted(results) == [False, True]
    with db.db_connection() as conn:
        completed = conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE event_type = 'password_reset_completed'"
        ).fetchone()[0]
    assert completed == 1


def test_password_reset_request_stays_generic_when_smtp_fails(tmp_path, monkeypatch):
    import api.auth as auth

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "reset-smtp.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    monkeypatch.setenv("AUTH_EXPOSE_RESET_TOKEN", "false")
    db.init_db()
    client = TestClient(app)
    assert client.post(
        "/api/v1/auth/register",
        json={"email": "delivery@example.com", "password": "very-secret"},
    ).status_code == 200
    monkeypatch.setattr(
        auth, "_send_reset_email", lambda *_args: (_ for _ in ()).throw(OSError("smtp down"))
    )

    known = client.post(
        "/api/v1/auth/password/reset/request", json={"email": "delivery@example.com"}
    )
    unknown = client.post(
        "/api/v1/auth/password/reset/request", json={"email": "missing@example.com"}
    )

    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json() == {"ok": True}


def test_user_can_manage_active_sessions(tmp_path, monkeypatch):
    app.dependency_overrides.pop(get_current_user_id, None)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "sessions.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    db.init_db()

    first = TestClient(app)
    second = TestClient(app)
    assert first.post(
        "/api/v1/auth/register",
        json={"email": "sessions@example.com", "password": "very-secret"},
    ).status_code == 200
    assert second.post(
        "/api/v1/auth/login",
        json={"email": "sessions@example.com", "password": "very-secret"},
    ).status_code == 200

    sessions = first.get("/api/v1/auth/sessions")
    assert sessions.status_code == 200
    rows = sessions.json()
    assert len(rows) == 2
    current = next(row for row in rows if row["current"])
    other = next(row for row in rows if not row["current"])

    current_revoke = first.delete(f"/api/v1/auth/sessions/{current['id']}")
    assert current_revoke.status_code == 400
    assert current_revoke.headers["x-error-code"] == "current_session"

    other_revoke = first.delete(f"/api/v1/auth/sessions/{other['id']}")
    assert other_revoke.status_code == 200
    assert second.get("/api/v1/auth/me").status_code == 401
    assert first.get("/api/v1/auth/me").status_code == 200


def test_user_can_revoke_other_sessions_in_bulk(tmp_path, monkeypatch):
    app.dependency_overrides.pop(get_current_user_id, None)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "sessions-bulk.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    db.init_db()

    first = TestClient(app)
    second = TestClient(app)
    third = TestClient(app)
    assert first.post(
        "/api/v1/auth/register",
        json={"email": "bulk-sessions@example.com", "password": "very-secret"},
    ).status_code == 200
    for client in (second, third):
        assert client.post(
            "/api/v1/auth/login",
            json={"email": "bulk-sessions@example.com", "password": "very-secret"},
        ).status_code == 200

    revoked = first.post("/api/v1/auth/sessions/revoke-others")
    assert revoked.status_code == 200
    assert revoked.json()["revoked"] == 2
    assert first.get("/api/v1/auth/me").status_code == 200
    assert second.get("/api/v1/auth/me").status_code == 401
    assert third.get("/api/v1/auth/me").status_code == 401


def test_admin_email_bootstrap_can_list_users(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "admin.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret")
    monkeypatch.setenv("ADMIN_EMAILS", "admin@example.com")
    db.init_db()
    client = TestClient(app)

    registered = client.post(
        "/api/auth/register",
        json={"email": "admin@example.com", "password": "very-secret"},
    )
    assert registered.status_code == 200
    assert registered.json()["role"] == "admin"

    users = client.get("/api/auth/admin/users")
    assert users.status_code == 200
    assert any(row["email"] == "admin@example.com" for row in users.json())
