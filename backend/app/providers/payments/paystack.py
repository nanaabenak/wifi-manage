"""Live Paystack HTTP adapter.

Secrets stay in env (`PAYSTACK_SECRET_KEY`). This module never invents a
successful charge — initialize and verify call Paystack; webhook signatures are
HMAC-SHA512 of the raw body per Paystack docs.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional

import httpx

from app.core.config import settings
from app.core.errors import ServiceError
from app.providers.payments.stub import PaymentInitResult, PaymentProvider

logger = logging.getLogger("app.providers.payments.paystack")

PAYSTACK_BASE_URL = "https://api.paystack.co"


def amount_to_subunits(amount: Decimal | float | str, currency: str = "GHS") -> int:
    """Paystack amounts are the smallest currency unit (pesewas for GHS)."""
    value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(value * 100)


def subunits_to_amount(subunits: int | float | str) -> Decimal:
    return (Decimal(str(subunits)) / Decimal(100)).quantize(Decimal("0.01"))


@dataclass
class PaystackVerification:
    """Normalized result of GET /transaction/verify/:reference."""

    ok: bool
    reference: str
    status: str
    amount_subunits: int
    currency: str
    paid_at: Optional[str] = None
    gateway_response: Optional[str] = None
    raw: Optional[dict[str, Any]] = None

    @property
    def amount(self) -> Decimal:
        return subunits_to_amount(self.amount_subunits)


class PaystackProvider(PaymentProvider):
    def __init__(
        self,
        *,
        secret_key: str | None = None,
        base_url: str = PAYSTACK_BASE_URL,
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self.secret_key = secret_key if secret_key is not None else settings.PAYSTACK_SECRET_KEY
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._transport = transport
        if not self.secret_key:
            raise ServiceError(
                "PAYSTACK_SECRET_KEY is not configured",
                code="paystack_misconfigured",
                status_code=500,
            )

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.secret_key}",
            "Content-Type": "application/json",
        }

    def _client(self) -> httpx.Client:
        kwargs: dict[str, Any] = {"timeout": self.timeout, "headers": self._headers()}
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.Client(**kwargs)

    def initialize(
        self,
        *,
        amount: float,
        email: str,
        reference: str,
        currency: str = "GHS",
        callback_url: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> PaymentInitResult:
        payload: dict[str, Any] = {
            "email": email,
            "amount": amount_to_subunits(amount, currency),
            "currency": currency.upper(),
            "reference": reference,
        }
        if callback_url:
            payload["callback_url"] = callback_url
        if metadata:
            payload["metadata"] = metadata

        with self._client() as client:
            response = client.post(f"{self.base_url}/transaction/initialize", json=payload)

        try:
            body = response.json()
        except ValueError as exc:
            raise ServiceError(
                "Paystack initialize returned non-JSON",
                code="paystack_protocol_error",
                status_code=502,
            ) from exc

        if response.status_code >= 400 or not body.get("status"):
            message = body.get("message") or f"HTTP {response.status_code}"
            logger.warning("paystack.initialize_failed reference=%s msg=%s", reference, message)
            raise ServiceError(
                f"Paystack initialize failed: {message}",
                code="paystack_initialize_failed",
                status_code=502,
            )

        data = body.get("data") or {}
        return PaymentInitResult(
            reference=reference,
            access_code=data.get("access_code"),
            authorization_url=data.get("authorization_url"),
        )

    def verify_transaction(self, *, reference: str) -> PaystackVerification:
        """Server-side truth: GET /transaction/verify/:reference."""
        with self._client() as client:
            response = client.get(f"{self.base_url}/transaction/verify/{reference}")

        try:
            body = response.json()
        except ValueError as exc:
            raise ServiceError(
                "Paystack verify returned non-JSON",
                code="paystack_protocol_error",
                status_code=502,
            ) from exc

        if response.status_code >= 400 or not body.get("status"):
            message = body.get("message") or f"HTTP {response.status_code}"
            raise ServiceError(
                f"Paystack verify failed: {message}",
                code="paystack_verify_failed",
                status_code=502,
            )

        data = body.get("data") or {}
        return PaystackVerification(
            ok=str(data.get("status", "")).lower() == "success",
            reference=str(data.get("reference") or reference),
            status=str(data.get("status") or ""),
            amount_subunits=int(data.get("amount") or 0),
            currency=str(data.get("currency") or "").upper(),
            paid_at=data.get("paid_at") or data.get("paidAt"),
            gateway_response=data.get("gateway_response"),
            raw=data,
        )

    def verify_webhook_signature(self, *, body: bytes, signature: str) -> bool:
        """
        Paystack docs: HMAC-SHA512 of the request body, keyed with the secret
        key, hex-encoded, compared to ``x-paystack-signature``.
        """
        if not signature:
            return False
        digest = hmac.new(
            self.secret_key.encode("utf-8"),
            body,
            hashlib.sha512,
        ).hexdigest()
        return hmac.compare_digest(digest, signature)
