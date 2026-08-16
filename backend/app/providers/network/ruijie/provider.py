"""`NetworkAccessProvider` implementation backed by Ruijie Cloud.

This adapter is the seam between NetManager's vendor-neutral provider contract
and the Ruijie client. It adds provisioning idempotency: writes are preceded by
a lookup, and an ambiguous write (timeout / 5xx) is reconciled by reading the
resource back rather than blindly retrying.

Enforcement operations Ruijie does not document (client kick, voucher
disable/delete, account disable) are refused here as well — nothing invents an
endpoint, and nothing reports success it cannot prove.
"""

from __future__ import annotations

import logging
from typing import Optional

from app.providers.network.base import (
    CapabilityDisabled,
    CustomCodeRejected,
    NetworkAccessProvider,
    ProviderResult,
)
from app.providers.network.ruijie import capabilities
from app.providers.network.ruijie.client import RuijieClientConfig, RuijieCloudClient
from app.providers.network.ruijie.errors import (
    RuijieAmbiguousWriteError,
    RuijieCapabilityNotDocumented,
    RuijieParameterError,
)
from app.providers.network.ruijie.models import SyncMeta
from app.providers.network.ruijie.voucher_code import (
    format_voucher_code,
    is_documented_format,
)

logger = logging.getLogger("app.providers.ruijie")


def _sync(meta: Optional[SyncMeta]) -> dict:
    return {"sync": meta.as_dict()} if meta else {}


class RuijieCloudProvider(NetworkAccessProvider):
    def __init__(self, client: RuijieCloudClient):
        self.client = client

    @classmethod
    def from_config(cls, config: RuijieClientConfig) -> "RuijieCloudProvider":
        return cls(RuijieCloudClient(config))

    def close(self) -> None:
        self.client.close()

    # --- health -----------------------------------------------------------

    def health(self) -> ProviderResult:
        response = self.client.health()
        return ProviderResult(
            ok=True,
            detail="Ruijie Cloud reachable and token accepted",
            raw={**_sync(response.meta), "body": response.body},
        )

    # --- vouchers ---------------------------------------------------------

    def create_voucher(
        self,
        *,
        group_id: str,
        custom_code: str | None = None,
        package_id: str | None = None,
        profile_id: str | None = None,
        **kwargs,
    ) -> ProviderResult:
        """
        Provision a voucher, preferring the caller's code via §2.3.2.

        Without a custom code this falls back to §2.3.1, which cannot be made
        idempotent (Ruijie picks the code and the caller has no key to look up),
        so an ambiguous failure is surfaced instead of silently retried.
        """
        if not profile_id or not package_id:
            raise ValueError(
                "Ruijie voucher creation needs profile_id (authProfileId) and "
                "package_id (userGroupId) from the plan binding"
            )

        if custom_code is None:
            vouchers = self.client.create_vouchers(
                group_id=group_id,
                profile=profile_id,
                user_group_id=package_id,
                quantity=1,
            )
            if not vouchers:
                return ProviderResult(
                    ok=False,
                    detail="Ruijie accepted voucher/create but returned no voucher rows",
                )
            voucher = vouchers[0]
            return ProviderResult(
                ok=True,
                code=voucher.code,
                provider_ref=voucher.uuid,
                detail="Voucher created with a Ruijie-generated code",
                raw={"voucher": voucher.raw},
            )

        code = custom_code if is_documented_format(custom_code) else format_voucher_code(custom_code)

        existing = self.client.find_voucher_by_code(code=code, group_id=group_id)
        if existing is not None:
            return ProviderResult(
                ok=True,
                code=existing.code,
                provider_ref=existing.uuid,
                detail="Voucher already present in Ruijie; create skipped (idempotent)",
                raw={"voucher": existing.raw},
            )

        try:
            response = self.client.create_custom_voucher(
                code=code, profile=profile_id, user_group_id=package_id, group_id=group_id
            )
            meta = response.meta
        except RuijieParameterError as exc:
            # Code 2 is deterministic: nothing was created, so the caller can
            # fall back to a Ruijie-generated code (ARCHITECTURE §4.3).
            raise CustomCodeRejected(code, f"Ruijie rejected voucher code {code!r}: {exc.message}") from exc
        except RuijieAmbiguousWriteError as exc:
            logger.warning(
                "ruijie.ambiguous_write endpoint=%s request_id=%s action=reconcile",
                exc.endpoint,
                exc.request_id,
            )
            reconciled = self.client.find_voucher_by_code(code=code, group_id=group_id)
            if reconciled is None:
                raise
            return ProviderResult(
                ok=True,
                code=reconciled.code,
                provider_ref=reconciled.uuid,
                detail="Ambiguous create reconciled: voucher exists in Ruijie",
                raw={"voucher": reconciled.raw},
            )

        # §2.3.2 returns only {code, msg}; read back for the uuid when possible.
        created = self.client.find_voucher_by_code(code=code, group_id=group_id)
        return ProviderResult(
            ok=True,
            code=code,
            provider_ref=created.uuid if created else None,
            detail="Custom voucher created",
            raw={**_sync(meta), "confirmed": created is not None},
        )

    # --- fixed accounts ---------------------------------------------------

    def create_fixed_account(
        self,
        *,
        group_id: str,
        username: str,
        password: str,
        package_id: str | None = None,
        profile_id: str | None = None,
        **kwargs,
    ) -> ProviderResult:
        if not profile_id or not package_id:
            raise ValueError(
                "Ruijie account creation needs profile_id and package_id "
                "(userGroupId) from the plan binding"
            )

        existing = self.client.find_account(username=username, group_id=group_id)
        if existing is not None:
            return ProviderResult(
                ok=True,
                code=existing.username,
                provider_ref=existing.uuid,
                detail="Account already present in Ruijie; create skipped (idempotent)",
                raw={"account": existing.raw},
            )

        try:
            response = self.client.create_account(
                username=username,
                password=password,
                profile_id=profile_id,
                user_group_id=package_id,
                group_id=group_id,
            )
            meta = response.meta
        except RuijieAmbiguousWriteError as exc:
            logger.warning(
                "ruijie.ambiguous_write endpoint=%s request_id=%s action=reconcile",
                exc.endpoint,
                exc.request_id,
            )
            reconciled = self.client.find_account(username=username, group_id=group_id)
            if reconciled is None:
                raise
            return ProviderResult(
                ok=True,
                code=reconciled.username,
                provider_ref=reconciled.uuid,
                detail="Ambiguous create reconciled: account exists in Ruijie",
                raw={"account": reconciled.raw},
            )

        created = self.client.find_account(username=username, group_id=group_id)
        return ProviderResult(
            ok=True,
            code=username,
            provider_ref=created.uuid if created else None,
            detail="Fixed account created",
            raw={**_sync(meta), "confirmed": created is not None},
        )

    def delete_fixed_account(self, *, account_id: str, **kwargs) -> ProviderResult:
        """§2.4.2 — `account_id` is the account name the delete API expects."""
        group_id = kwargs.get("group_id")
        response = self.client.delete_accounts(names=[account_id], group_id=group_id)
        return ProviderResult(
            ok=True,
            provider_ref=account_id,
            detail=(
                "Account delete accepted by Ruijie. Whether existing sessions "
                "drop immediately is unverified (blocker 6)."
            ),
            raw=_sync(response.meta),
        )

    def verify_credential(
        self,
        *,
        group_id: str,
        auth_kind: str,
        code: str,
        **kwargs,
    ) -> ProviderResult:
        """
        Read the credential back through the documented list APIs (§2.3.3 /
        §2.4.3).

        Needed because `customerCreate` returns only `{code:0,msg:"OK."}` and
        does not echo the voucher (UNKNOWN #20): the create call proves Ruijie
        accepted the request, this proves the credential exists.
        """
        if auth_kind == "voucher":
            record = self.client.find_voucher_by_code(code=code, group_id=group_id)
        else:
            record = self.client.find_account(username=code, group_id=group_id)

        if record is None:
            return ProviderResult(
                ok=False,
                detail=f"Ruijie has no {auth_kind} matching the stored credential",
            )
        if record.status_label == "expired":
            return ProviderResult(
                ok=False,
                provider_ref=record.uuid,
                detail=f"Ruijie reports this {auth_kind} as expired",
                raw={"status": record.status, "status_label": record.status_label},
            )
        return ProviderResult(
            ok=True,
            provider_ref=record.uuid,
            code=code,
            detail=f"Ruijie confirms the {auth_kind} exists ({record.status_label})",
            raw={"status": record.status, "status_label": record.status_label},
        )

    # --- clients ----------------------------------------------------------

    def list_online_clients(
        self,
        *,
        group_id: str,
        page_index: int = 1,
        page_size: int = 100,
        **kwargs,
    ) -> ProviderResult:
        page = self.client.list_online_clients(
            group_id=group_id, page_index=page_index, page_size=page_size
        )
        return ProviderResult(
            ok=True,
            detail=f"{len(page.items)} online client(s)",
            raw={
                **_sync(page.meta),
                "clients": [c.raw for c in page.items],
                "page_index": page_index,
                "page_size": page_size,
                "total": page.total,
            },
        )

    def kick_client(
        self, *, mac: str, group_id: str | None = None, **kwargs
    ) -> ProviderResult:
        """Refused: no disconnect endpoint exists in Manual V2.0.3."""
        refusal: RuijieCapabilityNotDocumented = capabilities.refuse("client_kick")
        raise CapabilityDisabled("ruijie.client_kick", str(refusal))
