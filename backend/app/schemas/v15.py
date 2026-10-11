from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class MessageOut(BaseModel):
    message: str
    success: bool = True


class CustomerRegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=8)
    full_name: str = ""
    phone: Optional[str] = None


class CustomerLoginRequest(BaseModel):
    email: str
    password: str


class CustomerTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str = "customer"
    email: str
    full_name: str
    customer_id: int


class LogoutRequest(BaseModel):
    all_sessions: bool = False


class LogoutResponse(BaseModel):
    message: str
    sessions_revoked: int


class PasswordResetRequest(BaseModel):
    email: str


class PasswordResetRequestResponse(BaseModel):
    message: str
    # Populated only in development so the flow is testable without email delivery.
    reset_token: Optional[str] = None


class PasswordResetConfirm(BaseModel):
    token: str
    new_password: str = Field(min_length=8)


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_type: str
    actor_id: int
    issued_at: datetime
    expires_at: datetime
    revoked_at: Optional[datetime] = None
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None


class CustomerProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None


class CustomerPasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    phone: Optional[str] = None
    full_name: str
    status: str
    created_at: datetime
    updated_at: datetime


class RuijieBindingIn(BaseModel):
    ruijie_group_id: Optional[str] = None
    ruijie_user_group_id: Optional[str] = None
    ruijie_profile_id: Optional[str] = None
    notes: Optional[str] = None


class PlanCreate(BaseModel):
    code: str
    name: str
    description: Optional[str] = None
    service_type: str
    price_amount: Decimal
    currency: str = "GHS"
    quota_mb: Optional[int] = None
    validity_hours: int
    max_devices: int = 2
    allow_custom_voucher_code: bool = False
    is_published: bool = False
    is_active: bool = True
    sort_order: int = 0
    ruijie_binding: Optional[RuijieBindingIn] = None


class PlanUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    price_amount: Optional[Decimal] = None
    currency: Optional[str] = None
    quota_mb: Optional[int] = None
    validity_hours: Optional[int] = None
    max_devices: Optional[int] = None
    allow_custom_voucher_code: Optional[bool] = None
    is_published: Optional[bool] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None
    ruijie_binding: Optional[RuijieBindingIn] = None


class RuijieBindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ruijie_group_id: Optional[str] = None
    ruijie_user_group_id: Optional[str] = None
    ruijie_profile_id: Optional[str] = None
    notes: Optional[str] = None


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: Optional[str] = None
    service_type: str
    price_amount: Decimal
    currency: str
    quota_mb: Optional[int] = None
    validity_hours: int
    max_devices: int
    allow_custom_voucher_code: bool
    is_published: bool
    is_active: bool
    sort_order: int
    ruijie_binding: Optional[RuijieBindingOut] = None


class ManualPaymentCreate(BaseModel):
    plan_id: int
    manual_reference: str
    manual_note: Optional[str] = None
    idempotency_key: Optional[str] = None
    custom_code_requested: Optional[str] = None


class ManualPaymentInstructionsOut(BaseModel):
    """Public payment destination details (from backend config, not secrets)."""

    title: str
    payment_number: Optional[str] = None
    payment_provider: Optional[str] = None
    account_name: Optional[str] = None
    account_number: Optional[str] = None
    bank_name: Optional[str] = None
    momo_number: Optional[str] = None
    momo_name: Optional[str] = None
    instructions: str
    delivery_sla_hours: int = 24


class VoucherLookupOut(BaseModel):
    """Read-only public usage for a single voucher code — no PII or credentials."""

    quota_mb: Optional[float] = None
    used_mb: float
    remaining_mb: Optional[float] = None
    expires_at: Optional[datetime] = None
    status: str


class PaystackPaymentCreate(BaseModel):
    plan_id: int
    idempotency_key: Optional[str] = None
    # Optional SPA return URL (e.g. https://app.example/c/payments/return)
    callback_url: Optional[str] = None


class PaymentReview(BaseModel):
    review_note: Optional[str] = None


class PaymentReject(BaseModel):
    """Rejection requires a reason for the audit trail."""

    review_note: str = Field(min_length=1)


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    plan_id: int
    subscription_id: Optional[int] = None
    amount: Decimal
    currency: str
    method: str
    status: str
    transaction_reference: str
    paystack_reference: Optional[str] = None
    manual_reference: Optional[str] = None
    manual_note: Optional[str] = None
    review_note: Optional[str] = None
    reviewer_admin_id: Optional[int] = None
    reviewed_at: Optional[datetime] = None
    confirmed_at: Optional[datetime] = None
    status_changed_at: Optional[datetime] = None
    authorization_url: Optional[str] = None
    created_at: datetime


class AdminPaymentOut(PaymentOut):
    """Admin list/detail enrichment."""

    customer_email: Optional[str] = None
    customer_name: Optional[str] = None
    plan_code: Optional[str] = None
    plan_name: Optional[str] = None


class CredentialOut(BaseModel):
    """Non-secret credential metadata. Secrets go through CredentialRevealOut."""

    model_config = ConfigDict(from_attributes=True)

    auth_kind: str
    display_code: str
    provider_code: str
    custom_code_requested: Optional[str] = None
    custom_code_status: str


class CredentialRevealOut(BaseModel):
    subscription_id: int
    auth_kind: str
    display_code: str
    provider_code: str
    password: Optional[str] = None
    custom_code_requested: Optional[str] = None
    custom_code_status: str
    provisioning_state: str
    is_usable: bool
    expires_at: Optional[datetime] = None


class SubscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    plan_id: int
    service_type: str
    status: str
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    quota_mb: Optional[int] = None
    used_mb: Decimal
    remaining_mb: Optional[Decimal] = None
    max_devices: int
    provider: str
    provider_status: str
    provisioning_state: str
    last_error: Optional[str] = None
    credentials: Optional[CredentialOut] = None


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subscription_id: int
    mac_normalized: str
    mac_display: Optional[str] = None
    ip_address: Optional[str] = None
    device_name: Optional[str] = None
    status: str
    first_seen_at: datetime
    last_seen_at: datetime
    connected_at: Optional[datetime] = None
    disconnected_at: Optional[datetime] = None
    total_traffic_mb: Decimal


class DeviceUpsertIn(BaseModel):
    mac: str
    ip_address: Optional[str] = None
    device_name: Optional[str] = None
    mark_online: bool = True


class UsageSummaryOut(BaseModel):
    subscription_id: int
    quota_mb: Optional[int] = None
    used_mb: float
    remaining_mb: Optional[float] = None
    source: str
    live_sync_enabled: bool
    last_synced_at: Optional[datetime] = None
    message: Optional[str] = None


class UsageSnapshotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subscription_id: int
    captured_at: datetime
    used_mb: Decimal
    source: str


class DeviceReleaseOut(BaseModel):
    """Result of freeing a concurrent-device slot."""

    device: DeviceOut
    slot_released: bool
    network_disconnected: bool
    slots_in_use: int
    max_devices: int
    detail: str


class AccessStateOut(BaseModel):
    subscription_id: int
    status: str
    is_usable: bool
    reasons: list[str]
    quota_mb: Optional[int] = None
    used_mb: float
    remaining_mb: Optional[float] = None
    ends_at: Optional[datetime] = None
    can_renew: bool
    renew_plan_id: int
    device_slots: int
    devices_online: int
    network_revocation_supported: bool
    client_disconnect_supported: bool
    message: Optional[str] = None


class EnforcementOut(BaseModel):
    subscription_id: int
    reasons: list[str]
    changed: bool
    status: str
    revoke: Optional[dict] = None
    disconnect: Optional[dict] = None
    detail: Optional[str] = None


class RestoreOut(BaseModel):
    restored: bool
    verification: str
    detail: str


class DeviceUsageOut(BaseModel):
    mac_normalized: str
    mac_display: Optional[str] = None
    status: str
    last_seen_at: Optional[datetime] = None
    used_mb: float


class UsageBreakdownOut(BaseModel):
    """Per-device usage that adds up to the subscription total."""

    subscription_id: int
    source: str
    total_mb: float
    devices: list[DeviceUsageOut]


class TrafficRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subscription_id: Optional[int] = None
    mac_normalized: str
    recorded_at: datetime
    upload_mb: Decimal
    download_mb: Decimal
    total_mb: Decimal
    provider_source: str
    provider_ref: Optional[str] = None
    sync_batch_id: Optional[str] = None


class JobRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_name: str
    status: str
    started_at: datetime
    finished_at: Optional[datetime] = None
    rows_touched: int
    error_message: Optional[str] = None
    meta: Optional[dict] = None


class JobStatusOut(BaseModel):
    job_name: str
    last_attempt_at: Optional[datetime] = None
    last_attempt_status: Optional[str] = None
    last_success_at: Optional[datetime] = None
    last_duration_ms: Optional[int] = None
    last_error: Optional[str] = None
    failure_count: int
    records_processed: int
    records_rejected: int
    skipped_reason: Optional[str] = None


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    body: str
    status: str
    event_type: str
    channel: str
    created_at: datetime


class PayoutCreate(BaseModel):
    amount: Decimal = Field(gt=0)
    method_note: Optional[str] = None
    note: Optional[str] = None
    currency: str = "GHS"


class ObligationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payment_id: int
    customer_id: int
    subscription_id: Optional[int] = None
    gross_amount: Decimal
    owner_share_amount: Decimal
    allocated_amount: Decimal
    status: str
    opened_at: datetime


class PayoutOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    amount: Decimal
    currency: str
    paid_at: datetime
    method_note: Optional[str] = None
    note: Optional[str] = None
    admin_id: int


class AccountingDashboardOut(BaseModel):
    outstanding_payable: float
    open_obligation_count: int
    next_obligation_id: Optional[int] = None


class CustomerStatusUpdate(BaseModel):
    status: str


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_type: str
    actor_id: Optional[str] = None
    action: str
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    data: Optional[dict[str, Any]] = None
    created_at: datetime
