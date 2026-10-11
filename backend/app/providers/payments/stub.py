"""Payment provider stubs and factory."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from app.core.config import settings
from app.core.errors import ServiceError


@dataclass
class PaymentInitResult:
    reference: str
    access_code: Optional[str] = None
    authorization_url: Optional[str] = None


class PaymentProvider(ABC):
    @abstractmethod
    def initialize(
        self, *, amount: float, email: str, reference: str, currency: str = "GHS"
    ) -> PaymentInitResult: ...

    @abstractmethod
    def verify_webhook_signature(self, *, body: bytes, signature: str) -> bool: ...


class DisabledPaystackProvider(PaymentProvider):
    def initialize(
        self, *, amount: float, email: str, reference: str, currency: str = "GHS"
    ) -> PaymentInitResult:
        raise ServiceError(
            "Paystack is not enabled. Use manual payment or enable PAYSTACK_ENABLED.",
            code="paystack_disabled",
            status_code=503,
        )

    def verify_webhook_signature(self, *, body: bytes, signature: str) -> bool:
        return False


def get_payment_provider() -> PaymentProvider:
    if not settings.PAYSTACK_ENABLED:
        return DisabledPaystackProvider()
    if not settings.PAYSTACK_SECRET_KEY:
        raise ServiceError(
            "PAYSTACK_ENABLED is true but PAYSTACK_SECRET_KEY is empty",
            code="paystack_misconfigured",
            status_code=500,
        )
    from app.providers.payments.paystack import PaystackProvider

    return PaystackProvider()
