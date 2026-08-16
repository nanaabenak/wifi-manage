"""Payment provider stubs — Paystack HTTP not implemented in Agent 7."""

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
    def initialize(self, *, amount: float, email: str, reference: str, currency: str = "GHS") -> PaymentInitResult: ...

    @abstractmethod
    def verify_webhook_signature(self, *, body: bytes, signature: str) -> bool: ...


class DisabledPaystackProvider(PaymentProvider):
    def initialize(self, *, amount: float, email: str, reference: str, currency: str = "GHS") -> PaymentInitResult:
        raise ServiceError(
            "Paystack is not enabled. Use manual payment or enable PAYSTACK_ENABLED after integration.",
            code="paystack_disabled",
            status_code=503,
        )

    def verify_webhook_signature(self, *, body: bytes, signature: str) -> bool:
        return False


def get_payment_provider() -> PaymentProvider:
    if settings.PAYSTACK_ENABLED:
        # Live Paystack adapter lands in a later milestone — refuse silent fake success.
        raise ServiceError(
            "PAYSTACK_ENABLED is true but live Paystack provider is not implemented yet.",
            code="paystack_not_implemented",
            status_code=501,
        )
    return DisabledPaystackProvider()
