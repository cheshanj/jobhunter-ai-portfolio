"""Server-side admin safeguard tests.

These tests use real session cookies and clear the global autouse dependency
overrides so auth and role checks are exercised end-to-end.
"""
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from api.auth import get_current_user, get_current_user_id
from api.main import app
from db import database as db


def _real_auth_client(app_instance):
    """Return a TestClient with real auth (no dependency overrides)."""
    app_instance.dependency_overrides.pop(get_current_user_id, None)
    app_instance.dependency_overrides.pop(get_current_user, None)
    return TestClient(app_instance)


def _setup(tmp_path, monkeypatch, *, admin_email="admin@example.com", extra_users=None):
    """Bootstrap a fresh DB with one admin and optional extra users. Returns (client, admin_id)."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "safeguards.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret-key-32-chars-minimum!!")
    monkeypatch.setenv("ADMIN_EMAILS", admin_email)
    db.init_db()
    client = _real_auth_client(app)

    resp = client.post("/api/v1/auth/register",
                       json={"email": admin_email, "password": "admin-pass"})
    assert resp.status_code == 200
    admin_id = resp.json()["id"]

    for email, _role in (extra_users or []):
        r = client.post("/api/v1/auth/register",
                        json={"email": email, "password": "user-pass"})
        assert r.status_code == 200
    client.post("/api/v1/auth/login", json={"email": admin_email, "password": "admin-pass"})

    return client, admin_id


# ── Non-admin blocked from admin routes ──────────────────────────────────────

def test_non_admin_blocked_from_user_list(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "nonadmin.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret-key-32-chars-minimum!!")
    db.init_db()
    client = _real_auth_client(app)
    client.post("/api/v1/auth/register",
                json={"email": "plain@example.com", "password": "plain-pass-1"})
    resp = client.get("/api/v1/auth/admin/users")
    assert resp.status_code == 403


def test_non_admin_blocked_from_role_change(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "nonadmin2.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret-key-32-chars-minimum!!")
    db.init_db()
    client = _real_auth_client(app)
    r = client.post("/api/v1/auth/register",
                    json={"email": "plain@example.com", "password": "plain-pass-2"})
    user_id = r.json()["id"]
    resp = client.patch(f"/api/v1/auth/admin/users/{user_id}/role",
                        json={"role": "admin"})
    assert resp.status_code == 403


def test_non_admin_blocked_from_deactivate(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "nonadmin3.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret-key-32-chars-minimum!!")
    db.init_db()
    client = _real_auth_client(app)
    r = client.post("/api/v1/auth/register",
                    json={"email": "plain@example.com", "password": "plain-pass-3"})
    user_id = r.json()["id"]
    resp = client.post(f"/api/v1/auth/admin/users/{user_id}/deactivate",
                       json={"confirm_email": "plain@example.com",
                             "admin_password": "plain-pass-3"})
    assert resp.status_code == 403


# ── Last-admin protection ─────────────────────────────────────────────────────

def test_last_admin_demotion_blocked(tmp_path, monkeypatch):
    client, admin_id = _setup(tmp_path, monkeypatch)
    resp = client.patch(f"/api/v1/auth/admin/users/{admin_id}/role",
                        json={"role": "user"})
    # self_role_change fires before last_admin when it's the same user
    assert resp.status_code == 400


def test_last_admin_demotion_blocked_service_level(tmp_path, monkeypatch):
    """Service raises ValueError('last_admin') when the last admin would be demoted."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "last-admin-svc.db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret-key-32-chars-minimum!!")
    monkeypatch.setenv("ADMIN_EMAILS", "admin@example.com")
    db.init_db()
    client = _real_auth_client(app)
    # Register admin (gets role=admin via ADMIN_EMAILS) and a plain user
    admin_r = client.post("/api/v1/auth/register",
                          json={"email": "admin@example.com", "password": "admin-pass"})
    plain_r = client.post("/api/v1/auth/register",
                          json={"email": "plain@example.com", "password": "plain-pass-svc"})
    admin_id = admin_r.json()["id"]
    plain_id = plain_r.json()["id"]

    # Plain user tries to demote the only admin — service raises last_admin
    # (plain_id != admin_id so self_role_change doesn't fire)
    import pytest as _pytest
    from services.auth import admin_update_role
    with _pytest.raises(ValueError, match="last_admin"):
        admin_update_role(
            target_user_id=admin_id,
            role="user",
            admin_user_id=plain_id,
        )


def test_second_admin_can_be_demoted(tmp_path, monkeypatch):
    client, admin_id = _setup(
        tmp_path, monkeypatch,
        extra_users=[("second@example.com", "user")]
    )
    users = client.get("/api/v1/auth/admin/users").json()
    second_id = next(u["id"] for u in users if u["email"] == "second@example.com")
    promote = client.patch(f"/api/v1/auth/admin/users/{second_id}/role",
                           json={"role": "admin"})
    assert promote.status_code == 200

    # Now demote second — should succeed (2 admins → 1)
    demote = client.patch(f"/api/v1/auth/admin/users/{second_id}/role",
                          json={"role": "user"})
    assert demote.status_code == 200
    assert demote.json()["role"] == "user"


def test_concurrent_admin_demotions_leave_one_active_admin(tmp_path, monkeypatch):
    client, first_id = _setup(
        tmp_path,
        monkeypatch,
        extra_users=[("second@example.com", "user"), ("actor@example.com", "user")],
    )
    users = client.get("/api/v1/auth/admin/users").json()
    second_id = next(u["id"] for u in users if u["email"] == "second@example.com")
    actor_id = next(u["id"] for u in users if u["email"] == "actor@example.com")
    assert client.patch(
        f"/api/v1/auth/admin/users/{second_id}/role", json={"role": "admin"}
    ).status_code == 200

    from services.auth import admin_update_role

    def demote(user_id):
        try:
            admin_update_role(user_id, "user", actor_id)
            return "ok"
        except ValueError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(demote, (first_id, second_id)))

    assert sorted(results) == ["last_admin", "ok"]
    with db.db_connection() as conn:
        active_admins = conn.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1"
        ).fetchone()[0]
    assert active_admins == 1


# ── Self-demotion blocked ─────────────────────────────────────────────────────

def test_admin_cannot_change_own_role(tmp_path, monkeypatch):
    client, admin_id = _setup(
        tmp_path, monkeypatch,
        extra_users=[("second@example.com", "user")]
    )
    users = client.get("/api/v1/auth/admin/users").json()
    second_id = next(u["id"] for u in users if u["email"] == "second@example.com")
    # Promote second to admin so last-admin rule doesn't fire
    client.patch(f"/api/v1/auth/admin/users/{second_id}/role", json={"role": "admin"})

    resp = client.patch(f"/api/v1/auth/admin/users/{admin_id}/role",
                        json={"role": "user"})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "self_role_change"


# ── Deactivate endpoint ───────────────────────────────────────────────────────

def test_admin_deactivate_wrong_password_returns_401(tmp_path, monkeypatch):
    client, admin_id = _setup(
        tmp_path, monkeypatch,
        extra_users=[("target@example.com", "user")]
    )
    users = client.get("/api/v1/auth/admin/users").json()
    target_id = next(u["id"] for u in users if u["email"] == "target@example.com")

    resp = client.post(f"/api/v1/auth/admin/users/{target_id}/deactivate",
                       json={"confirm_email": "target@example.com",
                             "admin_password": "wrong-password"})
    assert resp.status_code == 401


def test_admin_deactivate_wrong_email_confirm_returns_422(tmp_path, monkeypatch):
    client, admin_id = _setup(
        tmp_path, monkeypatch,
        extra_users=[("target@example.com", "user")]
    )
    users = client.get("/api/v1/auth/admin/users").json()
    target_id = next(u["id"] for u in users if u["email"] == "target@example.com")

    resp = client.post(f"/api/v1/auth/admin/users/{target_id}/deactivate",
                       json={"confirm_email": "wrong@example.com",
                             "admin_password": "admin-pass"})
    assert resp.status_code == 422


def test_admin_deactivate_success(tmp_path, monkeypatch):
    client, admin_id = _setup(
        tmp_path, monkeypatch,
        extra_users=[("target@example.com", "user")]
    )
    users = client.get("/api/v1/auth/admin/users").json()
    target_id = next(u["id"] for u in users if u["email"] == "target@example.com")

    resp = client.post(f"/api/v1/auth/admin/users/{target_id}/deactivate",
                       json={"confirm_email": "target@example.com",
                             "admin_password": "admin-pass"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is True

    # Deactivated user no longer appears as active
    users_after = client.get("/api/v1/auth/admin/users").json()
    active_ids = [u["id"] for u in users_after if u["is_active"]]
    assert target_id not in active_ids


# ── Audit events written ──────────────────────────────────────────────────────

def test_audit_event_written_on_role_change(tmp_path, monkeypatch):
    client, admin_id = _setup(
        tmp_path, monkeypatch,
        extra_users=[("other@example.com", "user")]
    )
    users = client.get("/api/v1/auth/admin/users").json()
    other_id = next(u["id"] for u in users if u["email"] == "other@example.com")
    client.patch(f"/api/v1/auth/admin/users/{other_id}/role", json={"role": "admin"})

    with db.db_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_events WHERE event_type = 'admin_role_changed' AND user_id = ?",
            (admin_id,)
        ).fetchall()
    assert len(rows) == 1
    assert "todeactivate@example.com" not in (rows[0]["summary"] or "")
    assert str(other_id) in dict(rows[0])["entity_id"]


def test_audit_event_written_on_admin_list_access(tmp_path, monkeypatch):
    client, admin_id = _setup(tmp_path, monkeypatch)
    client.get("/api/v1/auth/admin/users")

    with db.db_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_events WHERE event_type = 'admin_user_list_accessed' AND user_id = ?",
            (admin_id,)
        ).fetchall()
    assert len(rows) >= 1


def test_audit_event_written_on_deactivation(tmp_path, monkeypatch):
    client, admin_id = _setup(
        tmp_path, monkeypatch,
        extra_users=[("todeactivate@example.com", "user")]
    )
    users = client.get("/api/v1/auth/admin/users").json()
    target_id = next(u["id"] for u in users if u["email"] == "todeactivate@example.com")
    client.post(f"/api/v1/auth/admin/users/{target_id}/deactivate",
                json={"confirm_email": "todeactivate@example.com",
                      "admin_password": "admin-pass"})

    with db.db_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_events WHERE event_type = 'admin_user_deactivated' AND user_id = ?",
            (admin_id,)
        ).fetchall()
    assert len(rows) == 1
