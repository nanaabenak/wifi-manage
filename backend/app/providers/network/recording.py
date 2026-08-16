"""Recording provider — persists outbox intents; never calls Ruijie HTTP."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.provider import ProviderOutbox
from app.providers.network.base import (
    CapabilityDisabled,
    NetworkAccessProvider,
    ProviderResult,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RecordingNetworkProvider(NetworkAccessProvider):
    """
    Default V1.5 provider while Ruijie lab is BLOCKED / RUIJIE_ENABLED=false.
    Enqueues provider_outbox rows (deduped) instead of live API calls.
    """

    def __init__(self, db: Session):
        self.db = db

    def _enqueue(
        self,
        command: str,
        payload: dict[str, Any],
        dedupe_key: str,
    ) -> ProviderOutbox:
        existing = (
            self.db.query(ProviderOutbox)
            .filter(ProviderOutbox.dedupe_key == dedupe_key)
            .first()
        )
        if existing:
            return existing
        row = ProviderOutbox(
            command=command,
            payload=payload,
            status="pending",
            attempts=0,
            next_attempt_at=_utcnow(),
            dedupe_key=dedupe_key,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def health(self) -> ProviderResult:
        if not settings.RUIJIE_ENABLED:
            return ProviderResult(
                ok=False,
                skipped=True,
                detail="RUIJIE_ENABLED=false; recording provider active",
            )
        return ProviderResult(
            ok=False,
            skipped=True,
            detail="Live Ruijie provider not implemented in foundation; recording only",
        )

    def create_voucher(
        self,
        *,
        group_id: str,
        custom_code: str | None = None,
        package_id: str | None = None,
        profile_id: str | None = None,
        subscription_id: int | None = None,
    ) -> ProviderResult:
        if custom_code and not settings.RUIJIE_CUSTOM_VOUCHER_CODES:
            raise CapabilityDisabled("ruijie.custom_voucher_codes")
        key = f"provision:voucher:sub:{subscription_id or 'unknown'}"
        self._enqueue(
            "PROVISION",
            {
                "kind": "voucher",
                "group_id": group_id,
                "custom_code": custom_code,
                "package_id": package_id,
                "profile_id": profile_id,
                "subscription_id": subscription_id,
            },
            key,
        )
        return ProviderResult(
            ok=True,
            skipped=True,
            detail="PROVISION queued in provider_outbox (no live Ruijie call)",
        )

    def create_fixed_account(
        self,
        *,
        group_id: str,
        username: str,
        password: str,
        package_id: str | None = None,
        profile_id: str | None = None,
        subscription_id: int | None = None,
    ) -> ProviderResult:
        key = f"provision:account:sub:{subscription_id or username}"
        self._enqueue(
            "PROVISION",
            {
                "kind": "account",
                "group_id": group_id,
                "username": username,
                "package_id": package_id,
                "profile_id": profile_id,
                "subscription_id": subscription_id,
            },
            key,
        )
        return ProviderResult(
            ok=True,
            skipped=True,
            detail="PROVISION queued in provider_outbox (no live Ruijie call)",
        )

    def delete_fixed_account(self, *, account_id: str, subscription_id: int | None = None) -> ProviderResult:
        if not settings.RUIJIE_ACCOUNT_DELETE_REVOKE:
            raise CapabilityDisabled("ruijie.account_delete_revoke")
        key = f"revoke:account:{account_id}:sub:{subscription_id or 'x'}"
        self._enqueue(
            "REVOKE",
            {"kind": "account", "account_id": account_id, "subscription_id": subscription_id},
            key,
        )
        return ProviderResult(ok=True, skipped=True, detail="REVOKE queued")

    def kick_client(self, *, mac: str, group_id: str | None = None, subscription_id: int | None = None) -> ProviderResult:
        if not settings.RUIJIE_CLIENT_KICK:
            raise CapabilityDisabled("ruijie.client_kick")
        key = f"kick:{mac}:sub:{subscription_id or 'x'}"
        self._enqueue(
            "KICK_DEVICE",
            {"mac": mac, "group_id": group_id, "subscription_id": subscription_id},
            key,
        )
        return ProviderResult(ok=True, skipped=True, detail="KICK_DEVICE queued")

    def verify_credential(
        self,
        *,
        group_id: str,
        auth_kind: str,
        code: str,
        **kwargs,
    ) -> ProviderResult:
        return ProviderResult(
            ok=False,
            skipped=True,
            detail=(
                "Credential verification requires the live Ruijie provider; "
                "nothing was checked"
            ),
        )

    def list_online_clients(
        self,
        *,
        group_id: str,
        page_index: int = 1,
        page_size: int = 100,
        **kwargs,
    ) -> ProviderResult:
        if not settings.RUIJIE_LIVE_STA_SYNC:
            raise CapabilityDisabled("ruijie.live_sta_sync")
        return ProviderResult(
            ok=False,
            skipped=True,
            detail="Live STA sync requires RUIJIE_ENABLED and the Ruijie provider",
        )
