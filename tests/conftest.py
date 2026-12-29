import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.auth import _AUTH_RATE_LIMITER, get_current_user, get_current_user_id
from api.main import app

_MOCK_ADMIN = {"id": 1, "role": "admin", "email": "test@test.com", "is_active": 1}


@pytest.fixture(autouse=True)
def authenticated_api_tests(monkeypatch):
    """Override auth dependencies so API tests don't need a real session cookie.

    get_current_user returns an admin user so that admin-gated routes
    (scam override, score-all, etc.) are reachable in tests without
    spinning up a real DB or issuing a JWT.
    Note: GET /api/auth/me calls get_current_user(request) directly as a
    function (not a FastAPI Depends), so this override does not affect it.
    """
    # Real developer/deployment secrets from the ignored .env must never change
    # test behavior, constrain synthetic users, make network calls, or incur cost.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("PRIVATE_OWNER_EMAIL", "")
    monkeypatch.setenv("ADMIN_EMAILS", "")
    _AUTH_RATE_LIMITER.clear()
    app.dependency_overrides[get_current_user_id] = lambda: 1
    app.dependency_overrides[get_current_user] = lambda: _MOCK_ADMIN
    yield
    app.dependency_overrides.pop(get_current_user_id, None)
    app.dependency_overrides.pop(get_current_user, None)
    _AUTH_RATE_LIMITER.clear()
