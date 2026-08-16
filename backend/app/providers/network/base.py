"""Network Access Provider interface (no live Ruijie HTTP in foundation)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional


class ProviderError(Exception):
    """Base class for provider-layer failures, so services stay vendor-neutral."""


class CustomCodeRejected(ProviderError):
    """
    The provider refused a caller-supplied voucher code.

    Deterministic: nothing was created, so the caller may fall back to a
    provider-generated code within the same provisioning attempt.
    """

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class CapabilityDisabled(Exception):
    """Raised when a capability flag blocks an operation."""

    def __init__(self, capability: str, message: str | None = None):
        self.capability = capability
        super().__init__(message or f"Capability disabled: {capability}")


@dataclass
class ProviderResult:
    ok: bool
    skipped: bool = False
    provider_ref: Optional[str] = None
    code: Optional[str] = None
    secret: Optional[str] = None
    detail: Optional[str] = None
    raw: dict[str, Any] = field(default_factory=dict)


class NetworkAccessProvider(ABC):
    @abstractmethod
    def health(self) -> ProviderResult: ...

    @abstractmethod
    def create_voucher(
        self,
        *,
        group_id: str,
        custom_code: str | None = None,
        package_id: str | None = None,
        profile_id: str | None = None,
        **kwargs,
    ) -> ProviderResult: ...

    @abstractmethod
    def create_fixed_account(
        self,
        *,
        group_id: str,
        username: str,
        password: str,
        package_id: str | None = None,
        profile_id: str | None = None,
        **kwargs,
    ) -> ProviderResult: ...

    @abstractmethod
    def delete_fixed_account(self, *, account_id: str, **kwargs) -> ProviderResult: ...

    @abstractmethod
    def kick_client(self, *, mac: str, group_id: str | None = None, **kwargs) -> ProviderResult: ...

    @abstractmethod
    def list_online_clients(
        self,
        *,
        group_id: str,
        page_index: int = 1,
        page_size: int = 100,
        **kwargs,
    ) -> ProviderResult: ...

    def verify_credential(
        self,
        *,
        group_id: str,
        auth_kind: str,
        code: str,
        **kwargs,
    ) -> ProviderResult:
        """
        Read a provisioned credential back from the provider.

        Three distinct answers, because "we could not check" must never be
        mistaken for "it is not there":

            ok=True                  the credential exists and is usable
            ok=False, skipped=False  the provider says it is absent or expired
            ok=False, skipped=True   this provider cannot verify

        Default is "cannot verify" so providers without a read-back API are
        honest by construction.
        """
        return ProviderResult(
            ok=False,
            skipped=True,
            detail=f"{type(self).__name__} cannot verify credentials",
        )
