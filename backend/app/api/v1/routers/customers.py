"""Customer auth, session, and profile routes."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_customer, get_db, get_token_payload
from app.core.errors import ServiceError, raise_http
from app.core.rate_limit import (
    login_rate_limit,
    password_reset_rate_limit,
    register_rate_limit,
)
from app.models.customer import Customer
from app.schemas.v15 import (
    CustomerLoginRequest,
    CustomerOut,
    CustomerPasswordChange,
    CustomerProfileUpdate,
    CustomerRegisterRequest,
    CustomerTokenResponse,
    LogoutRequest,
    LogoutResponse,
    MessageOut,
    PasswordResetConfirm,
    PasswordResetRequest,
    PasswordResetRequestResponse,
    SessionOut,
)
from app.services import auth as auth_service
from app.services import customers as customer_service
from app.services.audit import record_audit

router = APIRouter(prefix="/customers", tags=["Customers"])


def _issue(db: Session, request: Request, customer: Customer) -> str:
    return auth_service.issue_session(
        db,
        actor_type="customer",
        actor_id=customer.id,
        claims={"sub": customer.email, "role": "customer", "uid": customer.id},
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


@router.post(
    "/register",
    response_model=CustomerTokenResponse,
    dependencies=[Depends(register_rate_limit)],
)
def register(
    body: CustomerRegisterRequest, request: Request, db: Session = Depends(get_db)
):
    try:
        customer = customer_service.register_customer(
            db,
            email=body.email,
            password=body.password,
            full_name=body.full_name,
            phone=body.phone,
        )
        token = _issue(db, request, customer)
        db.commit()
    except ServiceError as err:
        db.rollback()
        raise_http(err)

    return CustomerTokenResponse(
        access_token=token,
        email=customer.email,
        full_name=customer.full_name,
        customer_id=customer.id,
    )


@router.post(
    "/login",
    response_model=CustomerTokenResponse,
    dependencies=[Depends(login_rate_limit)],
)
def login(body: CustomerLoginRequest, request: Request, db: Session = Depends(get_db)):
    try:
        customer = customer_service.authenticate_customer(
            db, email=body.email, password=body.password
        )
        token = _issue(db, request, customer)
        record_audit(
            db,
            actor_type="customer",
            actor_id=customer.id,
            action="auth.login",
            entity_type="customer",
            entity_id=customer.id,
        )
        db.commit()
    except ServiceError as err:
        db.rollback()
        raise_http(err)

    return CustomerTokenResponse(
        access_token=token,
        email=customer.email,
        full_name=customer.full_name,
        customer_id=customer.id,
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    body: LogoutRequest | None = None,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
    payload: dict = Depends(get_token_payload),
):
    all_sessions = bool(body.all_sessions) if body else False
    count = auth_service.logout(
        db,
        jti=payload.get("jti"),
        actor_type="customer",
        actor_id=customer.id,
        all_sessions=all_sessions,
    )
    db.commit()
    return LogoutResponse(message="Logged out", sessions_revoked=count)


@router.get("/me/sessions", response_model=list[SessionOut])
def my_sessions(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return auth_service.list_sessions(db, actor_type="customer", actor_id=customer.id)


@router.post(
    "/password-reset/request",
    response_model=PasswordResetRequestResponse,
    dependencies=[Depends(password_reset_rate_limit)],
)
def password_reset_request(
    body: PasswordResetRequest, db: Session = Depends(get_db)
):
    raw = auth_service.request_password_reset(db, email=body.email)
    db.commit()

    # Never disclose whether the email exists.
    expose = raw if settings.APP_ENV == "development" else None
    return PasswordResetRequestResponse(
        message="If the account exists, reset instructions have been generated.",
        reset_token=expose,
    )


@router.post(
    "/password-reset/confirm",
    response_model=MessageOut,
    dependencies=[Depends(password_reset_rate_limit)],
)
def password_reset_confirm(
    body: PasswordResetConfirm, db: Session = Depends(get_db)
):
    try:
        auth_service.reset_password(
            db, token=body.token, new_password=body.new_password
        )
        db.commit()
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return MessageOut(message="Password reset. Please log in again.")


@router.get("/me", response_model=CustomerOut)
def me(customer: Customer = Depends(get_current_customer)):
    return customer


@router.patch("/me", response_model=CustomerOut)
def update_me(
    body: CustomerProfileUpdate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        customer_service.update_profile(
            db, customer, full_name=body.full_name, phone=body.phone
        )
        db.commit()
        db.refresh(customer)
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return customer


@router.post("/me/password", response_model=MessageOut)
def change_password(
    body: CustomerPasswordChange,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        customer_service.change_password(
            db,
            customer,
            current_password=body.current_password,
            new_password=body.new_password,
        )
        auth_service.revoke_all_sessions(
            db, actor_type="customer", actor_id=customer.id
        )
        db.commit()
    except ServiceError as err:
        db.rollback()
        raise_http(err)
    return MessageOut(message="Password changed. Please log in again.")
