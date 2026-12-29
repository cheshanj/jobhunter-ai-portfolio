"""Authentication routes."""
from __future__ import annotations

import hmac
import logging
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

from api.auth import (
    INVALID_CREDENTIALS_MESSAGE,
    authenticate_email_user,
    change_user_password,
    clear_auth_cookie,
    complete_oauth,
    create_reset_token,
    disconnect_provider,
    enforce_auth_rate_limit,
    get_current_user,
    get_current_user_id,
    linked_providers,
    oauth_login_url,
    public_user,
    register_email_user,
    require_recent_auth,
    reset_password_with_token,
    session_jti_from_request,
    set_auth_cookie,
)
from config import get_settings
from services import auth as auth_svc

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)


def _oauth_failure_code(exc: HTTPException) -> str:
    detail = str(exc.detail).lower()
    if exc.status_code == 403:
        return "account_not_allowed"
    if "token exchange" in detail:
        return "token_exchange_failed"
    if "id token" in detail or "identity claims" in detail:
        return "id_token_invalid"
    if "not configured" in detail or exc.status_code in {404, 409}:
        return "provider_unavailable"
    return "oauth_failed"


def _oauth_failure_redirect(provider: str, code: str) -> RedirectResponse:
    configured = get_settings().auth_success_redirect or "/"
    parsed = urlsplit(configured)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query.update({"oauth_error": code, "provider": provider})
    location = urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path or "/", urlencode(query), parsed.fragment)
    )
    response = RedirectResponse(location, status_code=303)
    response.delete_cookie(f"oauth_state_{provider}", path="/")
    return response


class AuthRequest(BaseModel):
    email: str
    password: str


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str


class PasswordResetRequest(BaseModel):
    email: str


class PasswordResetConfirmRequest(BaseModel):
    token: str
    new_password: str


class AccountDeleteRequest(BaseModel):
    confirm: str


class RoleUpdateRequest(BaseModel):
    role: str


class DeactivateRequest(BaseModel):
    confirm_email: str
    admin_password: str


class UserOut(BaseModel):
    id: int
    email: str | None = None
    display_name: str | None = None
    avatar_url: str | None = None
    role: str | None = None
    created_at: str | None = None
    last_login_at: str | None = None


class AuthStatusOut(BaseModel):
    authenticated: bool
    user: UserOut | None = None


class ProviderOut(BaseModel):
    id: int
    provider: str
    email: str | None = None
    email_verified: int | None = None
    created_at: str | None = None
    last_login_at: str | None = None


class SessionOut(BaseModel):
    id: int
    created_at: str | None = None
    expires_at: str | None = None
    current: bool = False


class AdminUserOut(BaseModel):
    id: int
    email: str | None = None
    display_name: str | None = None
    role: str | None = None
    is_active: int | None = None
    created_at: str | None = None
    last_login_at: str | None = None


def require_admin_user(user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


@router.post("/register", response_model=UserOut)
def register(body: AuthRequest, request: Request, response: Response):
    enforce_auth_rate_limit(request, "register")
    try:
        user = register_email_user(body.email, body.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    set_auth_cookie(response, int(user["id"]))
    return public_user(user)


@router.post("/login", response_model=UserOut)
def login(body: AuthRequest, request: Request, response: Response):
    enforce_auth_rate_limit(request, "login")
    user = authenticate_email_user(body.email, body.password)
    if user is None:
        raise HTTPException(
            status_code=401,
            detail={"code": "invalid_credentials", "message": INVALID_CREDENTIALS_MESSAGE},
        )
    set_auth_cookie(response, int(user["id"]))
    return public_user(user)


@router.post("/logout")
def logout(request: Request, response: Response):
    clear_auth_cookie(response, request)
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(request: Request):
    return public_user(get_current_user(request))


@router.get("/status", response_model=AuthStatusOut)
def auth_status(request: Request):
    """Return the optional browser session without using an error as control flow."""
    try:
        user = get_current_user(request)
    except HTTPException as exc:
        if exc.status_code == 401:
            return {"authenticated": False, "user": None}
        raise
    return {"authenticated": True, "user": public_user(user)}


@router.get("/providers", response_model=list[ProviderOut])
def providers(user_id: int = Depends(get_current_user_id)):
    return linked_providers(user_id)


@router.get("/sessions", response_model=list[SessionOut])
def sessions(request: Request, user_id: int = Depends(get_current_user_id)):
    from db.database import db_connection
    from db.repositories.users import list_active_auth_sessions

    current_jti = session_jti_from_request(request)
    with db_connection() as conn:
        rows = list_active_auth_sessions(conn, user_id)
    return [
        {
            "id": int(row["id"]),
            "created_at": row.get("created_at"),
            "expires_at": row.get("expires_at"),
            "current": bool(current_jti and row.get("jti") == current_jti),
        }
        for row in rows
    ]


@router.delete("/sessions/{session_id}")
def revoke_session(
    session_id: int,
    request: Request,
    user_id: int = Depends(get_current_user_id),
):
    from db.database import db_connection
    from db.repositories.settings import record_audit_event
    from db.repositories.users import list_active_auth_sessions, revoke_user_session_by_id

    current_jti = session_jti_from_request(request)
    with db_connection() as conn:
        active = list_active_auth_sessions(conn, user_id)
        target = next((row for row in active if int(row["id"]) == session_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail="Session not found.")
        if current_jti and target.get("jti") == current_jti:
            raise HTTPException(
                status_code=400,
                detail={"code": "current_session", "message": "Use logout to end the current session."},
            )
        ok = revoke_user_session_by_id(conn, user_id, session_id)
        if ok:
            record_audit_event(
                conn,
                user_id=user_id,
                event_type="session_revoked",
                entity_type="auth_session",
                entity_id=session_id,
                summary="User revoked an active session",
            )
    if not ok:
        raise HTTPException(status_code=404, detail="Session not found.")
    return {"ok": True}


@router.post("/sessions/revoke-others")
def revoke_other_sessions(request: Request, user_id: int = Depends(get_current_user_id)):
    from db.database import db_connection
    from db.repositories.settings import record_audit_event
    from db.repositories.users import revoke_other_user_sessions

    current_jti = session_jti_from_request(request)
    if not current_jti:
        raise HTTPException(status_code=401, detail="Authentication required.")
    with db_connection() as conn:
        revoked = revoke_other_user_sessions(conn, user_id, current_jti)
        record_audit_event(
            conn,
            user_id=user_id,
            event_type="other_sessions_revoked",
            entity_type="auth_session",
            entity_id=None,
            summary=f"User revoked {revoked} other active session(s)",
        )
    return {"ok": True, "revoked": revoked}


@router.delete("/providers/{provider}")
def unlink_provider(provider: str, user_id: int = Depends(get_current_user_id)):
    if provider == "email":
        raise HTTPException(status_code=422, detail="Email identity cannot be disconnected.")
    try:
        ok = disconnect_provider(user_id, provider)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=404, detail=f"No linked {provider} identity found.")
    return {"ok": True}


@router.post("/password/change")
def change_password(body: PasswordChangeRequest, user_id: int = Depends(get_current_user_id)):
    try:
        change_user_password(user_id, body.current_password, body.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True}


@router.post("/password/reset/request")
def request_password_reset(body: PasswordResetRequest, request: Request):
    enforce_auth_rate_limit(request, "password_reset")
    token = create_reset_token(body.email)
    payload: dict[str, object] = {"ok": True}
    if token and get_settings().auth_expose_reset_token:
        payload["reset_token"] = token
    return payload


@router.post("/password/reset/confirm")
def confirm_password_reset(body: PasswordResetConfirmRequest, request: Request):
    enforce_auth_rate_limit(request, "password_reset")
    try:
        ok = reset_password_with_token(body.token, body.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=422, detail="Invalid or expired reset token.")
    return {"ok": True}


@router.get("/account/export")
def export_account(user_id: int = Depends(get_current_user_id)):
    payload = auth_svc.export_account(user_id)
    return JSONResponse(
        payload,
        headers={"Content-Disposition": 'attachment; filename="jobhunter-account-export.json"'},
    )


@router.delete("/account")
def delete_account(
    body: AccountDeleteRequest,
    request: Request,
    response: Response,
    user_id: int = Depends(get_current_user_id),
):
    if body.confirm != "DELETE":
        raise HTTPException(status_code=422, detail='Type "DELETE" to confirm account deletion.')
    require_recent_auth(request)
    try:
        auth_svc.delete_account(user_id)
    except ValueError as exc:
        if str(exc) == "last_admin":
            raise HTTPException(
                status_code=409,
                detail={"code": "last_admin", "message": "The last active admin cannot delete their account."},
            ) from exc
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    clear_auth_cookie(response, request)
    return {"ok": True}


@router.get("/admin/users", response_model=list[AdminUserOut])
def admin_list_users(admin: dict = Depends(require_admin_user)):
    from db.database import db_connection
    from db.repositories.settings import record_audit_event
    result = auth_svc.admin_list_users()
    with db_connection() as conn:
        record_audit_event(
            conn,
            user_id=int(admin["id"]),
            event_type="admin_user_list_accessed",
            entity_type="user",
            entity_id=None,
            summary="Admin accessed user list",
        )
    return result


@router.patch("/admin/users/{target_user_id}/role", response_model=AdminUserOut)
def admin_update_role(
    target_user_id: int,
    body: RoleUpdateRequest,
    admin: dict = Depends(require_admin_user),
):
    try:
        user = auth_svc.admin_update_role(target_user_id, body.role, int(admin["id"]))
    except ValueError as exc:
        code = str(exc)
        if code == "last_admin":
            raise HTTPException(
                status_code=400,
                detail={"code": "last_admin",
                        "message": "Cannot demote the last active admin."},
            ) from exc
        if code == "self_role_change":
            raise HTTPException(
                status_code=400,
                detail={"code": "self_role_change",
                        "message": "Admins cannot change their own role."},
            ) from exc
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if user is None:
        raise HTTPException(status_code=404, detail=f"User {target_user_id} not found.")
    return user


@router.post("/admin/users/{target_user_id}/deactivate")
def admin_deactivate_user(
    target_user_id: int,
    body: DeactivateRequest,
    admin: dict = Depends(require_admin_user),
):
    try:
        ok = auth_svc.admin_deactivate_user(
            target_user_id,
            body.confirm_email,
            body.admin_password,
            int(admin["id"]),
        )
    except ValueError as exc:
        code = str(exc)
        if code == "wrong_password":
            raise HTTPException(
                status_code=401,
                detail={"code": "wrong_password",
                        "message": "Admin password is incorrect."},
            ) from exc
        if code == "confirm_mismatch":
            raise HTTPException(
                status_code=422,
                detail={"code": "confirm_mismatch",
                        "message": "confirm_email does not match the target user's email."},
            ) from exc
        if code == "last_admin":
            raise HTTPException(
                status_code=400,
                detail={"code": "last_admin",
                        "message": "Cannot deactivate the last active admin."},
            ) from exc
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=404, detail=f"User {target_user_id} not found.")
    return {"ok": True}


@router.get("/{provider}/login")
def oauth_login(provider: str, request: Request):
    url, state = oauth_login_url(request, provider)
    response = RedirectResponse(url)
    response.set_cookie(
        f"oauth_state_{provider}",
        state,
        max_age=600,
        httponly=True,
        secure=get_settings().auth_cookie_secure,
        samesite="lax",
        path="/",
    )
    return response


@router.get("/{provider}/signup")
def oauth_signup(provider: str, request: Request):
    return oauth_login(provider, request)


@router.get("/{provider}/callback")
async def oauth_callback(provider: str, request: Request):
    expected_state = request.cookies.get(f"oauth_state_{provider}")
    actual_state = request.query_params.get("state")
    if not expected_state or not actual_state or not hmac.compare_digest(expected_state, actual_state):
        logger.warning("%s OAuth callback rejected because its state was missing or invalid", provider)
        return _oauth_failure_redirect(provider, "session_expired")
    if request.query_params.get("error"):
        logger.info("%s OAuth authorization was declined by the provider", provider)
        return _oauth_failure_redirect(provider, "access_denied")
    try:
        user = await complete_oauth(provider, request)
    except HTTPException as exc:
        logger.warning(
            "%s OAuth callback failed with status %s",
            provider,
            exc.status_code,
        )
        return _oauth_failure_redirect(provider, _oauth_failure_code(exc))
    except Exception:
        logger.exception("%s OAuth callback failed unexpectedly", provider)
        return _oauth_failure_redirect(provider, "provider_unavailable")
    redirect_to = get_settings().auth_success_redirect
    response = RedirectResponse(redirect_to)
    response.delete_cookie(f"oauth_state_{provider}", path="/")
    set_auth_cookie(response, int(user["id"]))
    return response
