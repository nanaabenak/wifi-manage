"""Ruijie Cloud API client — the only place in NetManager that speaks to Ruijie.

Every method maps 1:1 onto an endpoint documented in API Reference Manual
V2.0.3 (see `endpoints.py` for section references). Capabilities the manual
does not describe are refused by `capabilities.refuse()` without issuing HTTP.

Nothing here is marked VERIFIED: `docs/v1.5/RUIJIE_VERIFICATION.md` records 21
BLOCKED live tests. Writes therefore require `allow_mutations`, and account
deletion additionally requires `allow_account_delete`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Iterator, NoReturn, Optional

from app.providers.network.ruijie import capabilities, endpoints
from app.providers.network.ruijie.errors import (
    RuijieMutationsDisabled,
    RuijieNotConfigured,
    RuijieProtocolError,
    RuijieTokenExpiredError,
)
from app.providers.network.ruijie.models import (
    AccountRecord,
    ClientRecord,
    Page,
    RuijieResponse,
    SyncMeta,
    VoucherRecord,
)
from app.providers.network.ruijie.tokens import TokenManager
from app.providers.network.ruijie.transport import RuijieTransport, TransportConfig

logger = logging.getLogger("app.providers.ruijie")

_LIST_KEYS = ("list", "data", "records", "items", "rows")
_CONTAINER_KEYS = ("data", "voucherData", "result", "accountData", "staData")
_TOTAL_KEYS = ("count", "total", "totalCount", "totalNum")


@dataclass
class RuijieClientConfig:
    base_url: str
    appid: str
    secret: str
    group_id: str = ""
    tenant_id: str = ""
    timeout: float = 15.0
    connect_timeout: float = 5.0
    max_attempts: int = 3
    backoff_base: float = 0.5
    allow_mutations: bool = False
    allow_account_delete: bool = False

    def transport_config(self) -> TransportConfig:
        return TransportConfig(
            base_url=self.base_url,
            timeout=self.timeout,
            connect_timeout=self.connect_timeout,
            max_attempts=self.max_attempts,
            backoff_base=self.backoff_base,
        )


def _extract_rows(body: dict[str, Any], endpoint_name: str, request_id: str) -> tuple[list[dict], Optional[int]]:
    """
    Pull the record collection out of a success envelope.

    The manual's field tables and examples disagree on nesting (`data.list`,
    `voucherData.list`, bare `list`), so several documented shapes are accepted.
    An unrecognized shape is a protocol error rather than a silent empty page.
    """

    def rows_from(node: Any) -> Optional[tuple[list[dict], Optional[int]]]:
        if isinstance(node, list):
            return [r for r in node if isinstance(r, dict)], None
        if not isinstance(node, dict):
            return None
        total = next(
            (int(node[k]) for k in _TOTAL_KEYS if isinstance(node.get(k), (int, str)) and str(node[k]).isdigit()),
            None,
        )
        for key in _LIST_KEYS:
            value = node.get(key)
            if isinstance(value, list):
                return [r for r in value if isinstance(r, dict)], total
        return None

    for container in _CONTAINER_KEYS:
        if container in body:
            found = rows_from(body[container])
            if found is not None:
                return found
    found = rows_from(body)
    if found is not None:
        return found

    raise RuijieProtocolError(
        "Ruijie response did not contain a recognizable record list",
        endpoint=endpoint_name,
        request_id=request_id,
        detail=sorted(body.keys()),
    )


class RuijieCloudClient:
    def __init__(
        self,
        config: RuijieClientConfig,
        *,
        transport: Optional[RuijieTransport] = None,
        tokens: Optional[TokenManager] = None,
    ):
        if not config.base_url:
            raise RuijieNotConfigured("RUIJIE_CLOUD_URL is not set")
        self.config = config
        self.transport = transport or RuijieTransport(config.transport_config())
        self.tokens = tokens or TokenManager(
            self.transport, appid=config.appid, secret=config.secret
        )

    def close(self) -> None:
        self.transport.close()

    # --- plumbing ---------------------------------------------------------

    def _require_mutations(self, operation: str) -> None:
        if not self.config.allow_mutations:
            raise RuijieMutationsDisabled(
                f"Refusing Ruijie write '{operation}': RUIJIE_ALLOW_MUTATIONS is false"
            )

    def _group(self, group_id: Optional[str]) -> str:
        resolved = group_id or self.config.group_id
        if not resolved:
            raise RuijieNotConfigured("RUIJIE_GROUP_ID is not set")
        return resolved

    def _call(
        self,
        method: str,
        path: str,
        *,
        endpoint_name: str,
        params: Optional[dict[str, Any]] = None,
        json_body: Any = None,
        idempotent: bool,
    ) -> RuijieResponse:
        query = dict(params or {})
        # `tenantId` shows up in one manual example but in no parameter table
        # (UNKNOWN #2): send it only when an operator configured it.
        if self.config.tenant_id:
            query.setdefault("tenantId", self.config.tenant_id)

        token = self.tokens.get()
        try:
            return self.transport.request(
                method,
                path,
                endpoint_name=endpoint_name,
                params=query,
                json_body=json_body,
                access_token=token,
                idempotent=idempotent,
            )
        except RuijieTokenExpiredError:
            # Code 4 means the call was rejected before execution, so retrying
            # once with a fresh token is safe even for writes.
            logger.info("ruijie.token_expired endpoint=%s action=refresh_retry", endpoint_name)
            token = self.tokens.refresh()
            return self.transport.request(
                method,
                path,
                endpoint_name=endpoint_name,
                params=query,
                json_body=json_body,
                access_token=token,
                idempotent=idempotent,
            )

    @staticmethod
    def _page(response: RuijieResponse, factory, *, page_index=None, page_size=None) -> Page:
        rows, total = _extract_rows(
            response.body, response.meta.endpoint, response.meta.request_id
        )
        meta = SyncMeta(
            endpoint=response.meta.endpoint,
            request_id=response.meta.request_id,
            fetched_at=response.meta.fetched_at,
            attempts=response.meta.attempts,
            duration_ms=response.meta.duration_ms,
            http_status=response.meta.http_status,
            code=response.meta.code,
            page_index=page_index,
            page_size=page_size,
            total=total,
        )
        return Page(items=[factory(r) for r in rows], meta=meta, total=total)

    # --- authentication / health (§2.1) -----------------------------------

    def authenticate(self) -> str:
        """§2.1.1 — obtain an access token. Returns nothing secret to callers."""
        self.tokens.acquire()
        return "authenticated"

    def health(self) -> RuijieResponse:
        """§2.1.3 — account/org detail, used as a connectivity + grant probe."""
        return self._call(
            "GET",
            endpoints.ORG_ACCOUNT_INFO,
            endpoint_name="org.account_info",
            idempotent=True,
        )

    # --- topology prerequisites (§2.2.1, §2.7.1) --------------------------

    def list_network_groups(self, *, depth: str = "BUILDING") -> RuijieResponse:
        if depth not in ("LOCATION", "BUILDING", "DEVICE"):
            raise ValueError("depth must be LOCATION, BUILDING or DEVICE (§2.2.1)")
        return self._call(
            "GET",
            endpoints.GROUP_TREE,
            endpoint_name="group.tree",
            params={"depth": depth},
            idempotent=True,
        )

    def list_user_groups(
        self, *, group_id: Optional[str] = None, page_index: int = 1, page_size: int = 100
    ) -> RuijieResponse:
        """§2.7.1 — packages carrying quota, timePeriod and noOfDevice."""
        gid = self._group(group_id)
        return self._call(
            "GET",
            endpoints.user_group_list(gid),
            endpoint_name="usergroup.list",
            params={"pageIndex": page_index, "pageSize": page_size},
            idempotent=True,
        )

    # --- vouchers (§2.3) --------------------------------------------------

    def create_vouchers(
        self,
        *,
        profile: str,
        user_group_id: str,
        quantity: int = 1,
        group_id: Optional[str] = None,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        email: Optional[str] = None,
        phone: Optional[str] = None,
        comment: Optional[str] = None,
    ) -> list[VoucherRecord]:
        """§2.3.1 Generate Voucher — Ruijie chooses the codes."""
        self._require_mutations("voucher.create")
        if not 1 <= quantity <= endpoints.VOUCHER_QUANTITY_MAX:
            raise ValueError(
                f"quantity must be 1..{endpoints.VOUCHER_QUANTITY_MAX} (§2.3.1)"
            )
        gid = self._group(group_id)
        body: dict[str, Any] = {
            "quantity": quantity,
            "profile": profile,
            "userGroupId": user_group_id,
        }
        for key, value in (
            ("firstName", first_name),
            ("lastName", last_name),
            ("email", email),
            ("phone", phone),
            ("comment", comment),
        ):
            if value:
                body[key] = value

        response = self._call(
            "POST",
            endpoints.voucher_create(gid),
            endpoint_name="voucher.create",
            json_body=body,
            idempotent=False,
        )
        return self._page(response, VoucherRecord.from_row).items

    def create_custom_voucher(
        self,
        *,
        code: str,
        profile: str,
        user_group_id: str,
        group_id: Optional[str] = None,
    ) -> RuijieResponse:
        """
        §2.3.2 Receive Customized Voucher.

        The documented success body is only `{"code":0,"msg":"OK."}` — it does
        not echo the voucher (UNKNOWN #20), so callers that need confirmation
        must read it back with `find_voucher_by_code`.
        """
        self._require_mutations("voucher.customer_create")
        from app.providers.network.ruijie.voucher_code import is_documented_format

        if not is_documented_format(code):
            raise ValueError(
                f"Voucher code {code!r} does not match the documented "
                "xxxx-xxxx / xxxx-xxxx-xxxx format (§2.3.2)"
            )
        gid = self._group(group_id)
        return self._call(
            "POST",
            endpoints.voucher_customer_create(gid, code),
            endpoint_name="voucher.customer_create",
            json_body={
                "groupId": gid,
                "profile": profile,
                "userGroupId": user_group_id,
            },
            idempotent=False,
        )

    def list_vouchers(
        self,
        *,
        group_id: Optional[str] = None,
        start: int = 0,
        page_size: int = endpoints.VOUCHER_PAGE_SIZE_MAX,
    ) -> Page:
        """§2.3.3 Query Voucher List (`start` is 0-based, pageSize 1–200)."""
        if not 1 <= page_size <= endpoints.VOUCHER_PAGE_SIZE_MAX:
            raise ValueError(
                f"page_size must be 1..{endpoints.VOUCHER_PAGE_SIZE_MAX} (§2.3.3)"
            )
        gid = self._group(group_id)
        response = self._call(
            "GET",
            endpoints.voucher_get_list(gid),
            endpoint_name="voucher.get_list",
            params={"start": start, "pageSize": page_size},
            idempotent=True,
        )
        return self._page(response, VoucherRecord.from_row, page_index=start, page_size=page_size)

    def iter_vouchers(
        self,
        *,
        group_id: Optional[str] = None,
        page_size: int = endpoints.VOUCHER_PAGE_SIZE_MAX,
        max_pages: int = 25,
    ) -> Iterator[VoucherRecord]:
        """Page through vouchers. No server-side code filter is documented."""
        start = 0
        for _ in range(max_pages):
            page = self.list_vouchers(group_id=group_id, start=start, page_size=page_size)
            if not page.items:
                return
            yield from page.items
            if len(page.items) < page_size:
                return
            start += page_size

    def find_voucher_by_code(
        self, *, code: str, group_id: Optional[str] = None, max_pages: int = 25
    ) -> Optional[VoucherRecord]:
        wanted = (code or "").strip().lower()
        for voucher in self.iter_vouchers(group_id=group_id, max_pages=max_pages):
            if (voucher.code or "").strip().lower() == wanted:
                return voucher
        return None

    # --- fixed accounts (§2.4) -------------------------------------------

    def create_account(
        self,
        *,
        username: str,
        password: str,
        profile_id: str,
        user_group_id: str,
        group_id: Optional[str] = None,
        vpn_enable: bool = False,
        comment: Optional[str] = None,
    ) -> RuijieResponse:
        """§2.4.1 Add Account. The password is sent once and never logged."""
        self._require_mutations("account.create")
        gid = self._group(group_id)
        body: dict[str, Any] = {
            "username": username,
            "password": password,
            "profileId": profile_id,
            "userGroupId": user_group_id,
            "vpnEnable": vpn_enable,
        }
        if comment:
            body["comment"] = comment
        return self._call(
            "POST",
            endpoints.account_create(gid),
            endpoint_name="account.create",
            json_body=body,
            idempotent=False,
        )

    def update_account(
        self,
        *,
        uuid: str,
        password: str,
        user_group_id: str,
        group_id: Optional[str] = None,
    ) -> RuijieResponse:
        """§2.4.4 — only password and userGroupId are documented as updatable."""
        self._require_mutations("account.update")
        gid = self._group(group_id)
        return self._call(
            "POST",
            endpoints.account_update(gid),
            endpoint_name="account.update",
            json_body={
                "uuid": uuid,
                "password": password,
                "userGroupId": user_group_id,
            },
            idempotent=False,
        )

    def delete_accounts(
        self, *, names: list[str], group_id: Optional[str] = None
    ) -> RuijieResponse:
        """
        §2.4.2 Delete Account — the only documented hard deprovision.

        Destructive and unproven (blocker 6: it is unknown whether deletion
        drops live sessions), so it needs its own flag on top of mutations.
        """
        self._require_mutations("account.delete")
        if not self.config.allow_account_delete:
            raise RuijieMutationsDisabled(
                "Refusing account.delete: RUIJIE_ACCOUNT_DELETE_REVOKE is false"
            )
        if not names:
            raise ValueError("names must contain at least one account name")
        gid = self._group(group_id)
        return self._call(
            "DELETE",
            endpoints.account_delete(gid),
            endpoint_name="account.delete",
            json_body={"names": names},
            idempotent=False,
        )

    def list_accounts(
        self,
        *,
        group_id: Optional[str] = None,
        start: int = 0,
        page_size: int = 100,
        name: Optional[str] = None,
        status: Optional[int] = None,
    ) -> Page:
        """§2.4.3 Query Account List (documented filters only)."""
        gid = self._group(group_id)
        params: dict[str, Any] = {"start": start, "pageSize": page_size}
        if name:
            params["name"] = name
        if status is not None:
            if status not in (1, 2, 3):
                raise ValueError("status must be 1, 2 or 3 (§2.4.3)")
            params["status"] = status
        response = self._call(
            "GET",
            endpoints.account_get_list(gid),
            endpoint_name="account.get_list",
            params=params,
            idempotent=True,
        )
        return self._page(response, AccountRecord.from_row, page_index=start, page_size=page_size)

    def find_account(
        self, *, username: str, group_id: Optional[str] = None
    ) -> Optional[AccountRecord]:
        page = self.list_accounts(group_id=group_id, name=username, page_size=100)
        wanted = (username or "").strip().lower()
        for account in page.items:
            if (account.username or "").strip().lower() == wanted:
                return account
        return None

    def account_status_summary(self, *, group_id: Optional[str] = None) -> RuijieResponse:
        """§2.4.6 — total / used / expired counters."""
        gid = self._group(group_id)
        return self._call(
            "GET",
            endpoints.account_status_summary(gid),
            endpoint_name="account.status_summary",
            idempotent=True,
        )

    # --- clients (§2.5.1, §3.0) ------------------------------------------

    def list_online_clients(
        self,
        *,
        group_id: Optional[str] = None,
        page_index: int = 1,
        page_size: int = 100,
        mac: Optional[str] = None,
        ssid: Optional[str] = None,
        sn: Optional[str] = None,
    ) -> Page:
        """§2.5.1 with `staType=currentUser`."""
        return self._sta_users(
            sta_type=endpoints.STA_TYPE_CURRENT,
            group_id=group_id,
            page_index=page_index,
            page_size=page_size,
            mac=mac,
            ssid=ssid,
            sn=sn,
        )

    def list_client_history(
        self,
        *,
        group_id: Optional[str] = None,
        page_index: int = 1,
        page_size: int = 100,
        mac: Optional[str] = None,
        ssid: Optional[str] = None,
        sn: Optional[str] = None,
    ) -> Page:
        """
        §2.5.1 with `staType=onofflineUserHistory`.

        The published example row looks online-shaped and no offline/end
        timestamp field is documented (blocker 15), so connection end times
        must not be derived from this until the schema is lab-captured.
        """
        return self._sta_users(
            sta_type=endpoints.STA_TYPE_HISTORY,
            group_id=group_id,
            page_index=page_index,
            page_size=page_size,
            mac=mac,
            ssid=ssid,
            sn=sn,
        )

    def _sta_users(
        self,
        *,
        sta_type: str,
        group_id: Optional[str],
        page_index: int,
        page_size: int,
        mac: Optional[str],
        ssid: Optional[str],
        sn: Optional[str],
    ) -> Page:
        gid = self._group(group_id)
        body: dict[str, Any] = {
            "groupId": gid,
            "pageSize": page_size,
            "pageIndex": page_index,
            "staType": sta_type,
        }
        for key, value in (("mac", mac), ("ssid", ssid), ("sn", sn)):
            if value:
                body[key] = value
        response = self._call(
            "POST",
            endpoints.STA_USERS,
            endpoint_name=f"sta.{sta_type}",
            json_body=body,
            idempotent=True,
        )
        return self._page(
            response, ClientRecord.from_row, page_index=page_index, page_size=page_size
        )

    def list_current_users(
        self,
        *,
        group_id: Optional[str] = None,
        page_index: int = 1,
        page_size: int = 100,
    ) -> Page:
        """§3.0 current client list (separate endpoint family from §2.5.1)."""
        gid = self._group(group_id)
        response = self._call(
            "GET",
            endpoints.CURRENT_USER,
            endpoint_name="client.current_user",
            params={"group_id": gid, "page_index": page_index, "page_size": page_size},
            idempotent=True,
        )
        return self._page(
            response, ClientRecord.from_row, page_index=page_index, page_size=page_size
        )

    # --- traffic (§2.6.2) -------------------------------------------------

    def get_device_flow_hour(
        self, *, sn: str, start_ms: int, end_ms: int
    ) -> RuijieResponse:
        """
        §2.6.2 device flow trend.

        Scoped to a gateway SN — not per MAC and not per voucher, so it cannot
        serve as a billing ledger (RUIJIE_API_NOTES §6.1).
        """
        return self._call(
            "POST",
            endpoints.FLOW_SHOW_HOUR,
            endpoint_name="flow.show_hour",
            json_body={"sn": sn, "startDate": start_ms, "endDate": end_ms},
            idempotent=True,
        )

    # --- refused: undocumented in V2.0.3 ----------------------------------

    def kick_client(self, *, mac: str, group_id: Optional[str] = None) -> NoReturn:
        raise capabilities.refuse("client_kick")

    def disable_voucher(self, *, code: str) -> NoReturn:
        raise capabilities.refuse("voucher_disable")

    def delete_voucher(self, *, code: str) -> NoReturn:
        raise capabilities.refuse("voucher_delete")

    def disable_account(self, *, username: str) -> NoReturn:
        raise capabilities.refuse("account_disable")

    def reset_account(self, *, names: list[str]) -> NoReturn:
        raise capabilities.refuse("account_reset")
