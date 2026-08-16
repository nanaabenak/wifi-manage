from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_user, get_token_payload
from app.core.rate_limit import login_rate_limit
from app.core.security import verify_password, hash_password
from app.models.admin import AdminUser
from app.schemas.auth import (
    LoginRequest,
    LoginResponse,
    ChangePasswordRequest,
    AdminUserResponse,
)
from app.schemas.v15 import LogoutRequest, LogoutResponse, SessionOut
from app.services import auth as auth_service
from app.services.audit import record_audit

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=LoginResponse, dependencies=[Depends(login_rate_limit)])
def login(request_body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    """Authenticate admin and return JWT token (V1.00 compatible)."""
    user = (
        db.query(AdminUser).filter(AdminUser.username == request_body.username).first()
    )

    if not user or not verify_password(request_body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    user.last_login = datetime.now(timezone.utc)

    token = auth_service.issue_session(
        db,
        actor_type="admin",
        actor_id=user.id,
        claims={"sub": user.username, "role": "admin", "uid": user.id},
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    record_audit(
        db,
        actor_type="admin",
        actor_id=user.id,
        action="auth.login",
        entity_type="admin",
        entity_id=user.id,
    )
    db.commit()

    return LoginResponse(
        access_token=token,
        username=user.username,
        role=user.role,
        must_change_password=user.must_change_password,
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    body: LogoutRequest | None = None,
    db: Session = Depends(get_db),
    current_user: AdminUser = Depends(get_current_user),
    payload: dict = Depends(get_token_payload),
):
    all_sessions = bool(body.all_sessions) if body else False
    count = auth_service.logout(
        db,
        jti=payload.get("jti"),
        actor_type="admin",
        actor_id=current_user.id,
        all_sessions=all_sessions,
    )
    db.commit()
    return LogoutResponse(message="Logged out", sessions_revoked=count)


@router.get("/sessions", response_model=list[SessionOut])
def sessions(
    db: Session = Depends(get_db),
    current_user: AdminUser = Depends(get_current_user),
):
    return auth_service.list_sessions(db, actor_type="admin", actor_id=current_user.id)


@router.post("/change-password")
def change_password(
    request_body: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: AdminUser = Depends(get_current_user),
    payload: dict = Depends(get_token_payload),
):
    """Change the current admin user's password."""
    if not verify_password(request_body.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    current_user.password_hash = hash_password(request_body.new_password)
    current_user.must_change_password = False

    # Invalidate other sessions but keep the caller signed in (V1.00 UX).
    current_jti = payload.get("jti")
    for session in auth_service.list_sessions(
        db, actor_type="admin", actor_id=current_user.id
    ):
        if session.revoked_at is None and session.jti != current_jti:
            auth_service.revoke_session(db, jti=session.jti)

    record_audit(
        db,
        actor_type="admin",
        actor_id=current_user.id,
        action="auth.password_change",
        entity_type="admin",
        entity_id=current_user.id,
    )
    db.commit()

    return {"message": "Password changed successfully", "success": True}


@router.get("/me", response_model=AdminUserResponse)
def get_me(current_user: AdminUser = Depends(get_current_user)):
    """Get current admin user info."""
    return current_user
