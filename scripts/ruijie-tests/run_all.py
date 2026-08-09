#!/usr/bin/env python3
"""
Isolated Ruijie Cloud API lab suite for NetManager V1.5 verification.

Not integrated into production. Credentials via environment / .env only.
Writes sanitized JSON under results/ and prints a readiness summary.
"""

from __future__ import annotations

import json
import random
import string
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from lib.client import RuijieClient  # noqa: E402
from lib.config import Config, load_config  # noqa: E402
from lib.result import BLOCKED, FAIL, PASS, TestResult, blocked  # noqa: E402
from lib.sanitize import sanitize, truncate  # noqa: E402

RESULTS_DIR = ROOT / "results"


def _rand_suffix(n: int = 4) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=n))


def _custom_code(prefix: str = "nm") -> str:
    # Documented formats: xxxx-xxxx or xxxx-xxxx-xxxx
    a = (prefix + _rand_suffix(2))[:4]
    b = _rand_suffix(4)
    return f"{a}-{b}"


def record_from_http(
    id_: str,
    name: str,
    *,
    http: dict,
    expected: str,
    ok: bool,
    actual: str,
    limitations: str = "",
) -> TestResult:
    return TestResult(
        id=id_,
        name=name,
        endpoint=f"{http.get('method')} {http.get('url')}",
        request={
            "params": http.get("request_params"),
            "body": http.get("request_body"),
        },
        sanitized_response=truncate(http.get("response")),
        http_status=http.get("http_status"),
        actual_behavior=actual,
        expected_behavior=expected,
        result=PASS if ok else FAIL,
        limitations=limitations,
    )


def biz_ok(http: dict) -> bool:
    if http.get("http_status") != 200:
        return False
    body = http.get("response") or {}
    if not isinstance(body, dict):
        return False
    if body.get("_error"):
        return False
    code = body.get("code")
    return code == 0 or code == "0"


# ---- individual tests -------------------------------------------------


def t01_auth(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "API authentication"
    endpoint = "POST /service/api/oauth20/client/access_token?token=<fixed>"
    expected = "HTTP 200 and business code 0 with accessToken"
    if not cfg.auth_ready:
        return blocked(
            "01",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: RUIJIE_APPID / RUIJIE_SECRET / RUIJIE_CLOUD_URL not configured",
            limitations="Apply for AppID/Secret via Ruijie; set scripts/ruijie-tests/.env",
        )
    assert client is not None
    http = client.authenticate()
    ok = bool(http.get("_authenticated")) and biz_ok(http)
    return record_from_http(
        "01",
        name,
        http=http,
        expected=expected,
        ok=ok,
        actual=(
            "Received accessToken"
            if ok
            else f"Auth failed http={http.get('http_status')} body={http.get('response')}"
        ),
        limitations="Idle 30-minute vs 30-day token expiry not validated in this suite",
    )


def t02_generate_voucher(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Generate voucher"
    endpoint = "POST /service/api/open/auth/voucher/create/{groupId}"
    expected = "Creates voucher(s); returns codeNo list"
    if not cfg.voucher_ready:
        return blocked(
            "02",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or RUIJIE_GROUP_ID / USER_GROUP_ID / PROFILE_ID",
        )
    if not cfg.allow_mutations:
        return blocked(
            "02",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: RUIJIE_ALLOW_MUTATIONS=0 (refusing to create live vouchers)",
            limitations="Set RUIJIE_ALLOW_MUTATIONS=1 in lab .env to enable",
        )
    assert client is not None
    http = client.request(
        "POST",
        f"/service/api/open/auth/voucher/create/{cfg.group_id}",
        json_body={
            "quantity": 1,
            "profile": cfg.profile_id,
            "userGroupId": int(cfg.user_group_id)
            if cfg.user_group_id.isdigit()
            else cfg.user_group_id,
            "comment": f"{cfg.test_prefix}-gen",
        },
    )
    ok = biz_ok(http)
    return record_from_http(
        "02",
        name,
        http=http,
        expected=expected,
        ok=ok,
        actual="Voucher create call completed" if ok else "Voucher create failed",
    )


def t03_custom_voucher(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Custom voucher code"
    endpoint = "POST /service/api/open/auth/voucher/customerCreate/{groupId}/{code}"
    expected = "Accepts PathParam code in xxxx-xxxx form; business code 0"
    if not cfg.voucher_ready:
        return blocked(
            "03",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or group/profile IDs",
            limitations="Also blocked: no live proof of format beyond docs",
        )
    if not cfg.allow_mutations:
        return blocked(
            "03",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: RUIJIE_ALLOW_MUTATIONS=0",
        )
    assert client is not None
    code = _custom_code(cfg.test_prefix[:2] or "nm")
    http = client.request(
        "POST",
        f"/service/api/open/auth/voucher/customerCreate/{cfg.group_id}/{code}",
        json_body={
            "groupId": str(cfg.group_id),
            "profile": cfg.profile_id,
            "userGroupId": str(cfg.user_group_id),
        },
    )
    ok = biz_ok(http)
    return record_from_http(
        "03",
        name,
        http=http,
        expected=expected,
        ok=ok,
        actual=f"customerCreate for code pattern tried (code redacted length={len(code)})",
        limitations="Uniqueness / invalid-format error matrix not exhaustively tested",
    )


def t04_retrieve_voucher(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Retrieve voucher"
    endpoint = "GET /service/api/open/auth/voucher/getList/{groupId}"
    expected = "Paged list with uuid/code/status fields"
    if not cfg.voucher_ready and not (cfg.auth_ready and cfg.group_id):
        return blocked(
            "04",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or RUIJIE_GROUP_ID",
        )
    if not cfg.auth_ready or not cfg.group_id:
        return blocked(
            "04",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or RUIJIE_GROUP_ID",
        )
    assert client is not None
    http = client.request(
        "GET",
        f"/service/api/open/auth/voucher/getList/{cfg.group_id}",
        params={"start": 0, "pageSize": 10},
    )
    ok = biz_ok(http)
    return record_from_http(
        "04",
        name,
        http=http,
        expected=expected,
        ok=ok,
        actual="getList returned" if ok else "getList failed",
    )


def t05_voucher_status(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Voucher status"
    endpoint = "GET /service/api/open/auth/voucher/getList/{groupId} → status"
    expected = "status values include 1 unused / 2 in-use / 3 expired per docs"
    if not cfg.auth_ready or not cfg.group_id:
        return blocked(
            "05",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or RUIJIE_GROUP_ID",
        )
    assert client is not None
    http = client.request(
        "GET",
        f"/service/api/open/auth/voucher/getList/{cfg.group_id}",
        params={"start": 0, "pageSize": 20},
    )
    body = http.get("response") or {}
    statuses = []
    voucher_data = body.get("voucherData") if isinstance(body, dict) else None
    lst = None
    if isinstance(voucher_data, dict):
        lst = voucher_data.get("list")
    if lst is None and isinstance(body, dict):
        lst = body.get("list")
    if isinstance(lst, list):
        for item in lst:
            if isinstance(item, dict) and "status" in item:
                statuses.append(str(item["status"]))
    ok = biz_ok(http)
    return record_from_http(
        "05",
        name,
        http=http,
        expected=expected,
        ok=ok,
        actual=f"Observed status values in sample page: {sorted(set(statuses)) or 'none'}",
        limitations="Full enum coverage (esp. expired=3) requires aged/exhausted vouchers",
    )


def t06_voucher_quota(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Voucher quota"
    endpoint = "getList fields quota/usedQuota; package list quota (MB)"
    expected = "Readable quota + usedQuota; package quota units are MB per docs"
    if not cfg.auth_ready or not cfg.group_id:
        return blocked(
            "06",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or RUIJIE_GROUP_ID",
        )
    assert client is not None
    http = client.request(
        "GET",
        f"/service/api/open/auth/voucher/getList/{cfg.group_id}",
        params={"start": 0, "pageSize": 10},
    )
    pkg = None
    if cfg.group_id:
        pkg = client.request(
            "GET",
            f"/service/api/intl/usergroup/list/{cfg.group_id}",
            params={"pageIndex": 0, "pageSize": 20},
        )
    ok = biz_ok(http)
    return TestResult(
        id="06",
        name=name,
        endpoint=endpoint,
        request={"voucher_getList": http.get("request_params"), "usergroup": True},
        sanitized_response={
            "voucher_getList": truncate(http.get("response")),
            "usergroup_list": truncate((pkg or {}).get("response")),
        },
        http_status=http.get("http_status"),
        actual_behavior=(
            "Fetched voucher list and package list"
            if ok
            else "Failed to fetch voucher/package quota fields"
        ),
        expected_behavior=expected,
        result=PASS if ok else FAIL,
        limitations="Quota unit consistency and enforcement timing not proven without traffic burn",
    )


def t07_voucher_expiration(cfg: Config, client: RuijieClient | None) -> TestResult:
    return blocked(
        "07",
        "Voucher expiration",
        endpoint="Package timePeriod + getList status/expiryTime (behavioral)",
        expected="After period from activation, voucher becomes unusable (status 3)",
        reason=(
            "BLOCKED: requires waiting through package Period after portal activation "
            "on real Wi‑Fi hardware; not executable as a short API-only call"
        ),
        limitations="Script can only observe expiryTime/status fields when credentials exist",
    )


def t08_create_account(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Create fixed account"
    endpoint = "POST /service/api/open/auth/account/create/{groupId}"
    expected = "Business code 0 creating username/password account"
    if not cfg.account_ready:
        return blocked(
            "08",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or group/profile IDs",
        )
    if not cfg.allow_mutations:
        return blocked(
            "08",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: RUIJIE_ALLOW_MUTATIONS=0",
        )
    assert client is not None
    username = f"{cfg.test_prefix}_{_rand_suffix(6)}"
    password = f"Nm{_rand_suffix(8)}"
    http = client.request(
        "POST",
        f"/service/api/open/auth/account/create/{cfg.group_id}",
        json_body={
            "username": username,
            "password": password,
            "profileId": cfg.profile_id,
            "userGroupId": int(cfg.user_group_id)
            if cfg.user_group_id.isdigit()
            else cfg.user_group_id,
            "vpnEnable": False,
            "comment": f"{cfg.test_prefix}-acct",
        },
    )
    # Do not persist plaintext password anywhere in result
    http["request_body"] = sanitize(http.get("request_body"))
    ok = biz_ok(http)
    return record_from_http(
        "08",
        name,
        http=http,
        expected=expected,
        ok=ok,
        actual="Account create attempted" if ok else "Account create failed",
        limitations="Created username retained only in transient process memory; re-query via getList",
    )


def t09_retrieve_account(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Retrieve fixed account"
    endpoint = "GET /service/api/open/auth/account/getList/{groupId}"
    expected = "List accounts with status/quota fields"
    if not cfg.auth_ready or not cfg.group_id:
        return blocked(
            "09",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or RUIJIE_GROUP_ID",
        )
    assert client is not None
    http = client.request(
        "GET",
        f"/service/api/open/auth/account/getList/{cfg.group_id}",
        params={"start": 0, "pageSize": 10},
    )
    ok = biz_ok(http)
    # Passwords may appear in API response — sanitize recursively
    return record_from_http(
        "09",
        name,
        http=http,
        expected=expected,
        ok=ok,
        actual="getList returned" if ok else "getList failed",
        limitations="API may return passwords in cleartext — always sanitize artifacts",
    )


def t10_update_account(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Update fixed account"
    endpoint = "POST /service/api/open/auth/account/update/{groupId}"
    expected = "Update password and/or userGroupId for known uuid"
    if not cfg.account_ready:
        return blocked(
            "10",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or group/profile IDs",
        )
    if not cfg.allow_mutations:
        return blocked(
            "10",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: RUIJIE_ALLOW_MUTATIONS=0",
        )
    assert client is not None
    listing = client.request(
        "GET",
        f"/service/api/open/auth/account/getList/{cfg.group_id}",
        params={"start": 0, "pageSize": 50, "name": cfg.test_prefix},
    )
    body = listing.get("response") or {}
    lst = body.get("list") if isinstance(body, dict) else None
    uuid = None
    if isinstance(lst, list):
        for item in lst:
            if isinstance(item, dict) and str(item.get("username", "")).startswith(
                cfg.test_prefix
            ):
                uuid = item.get("uuid")
                break
    if not uuid:
        return blocked(
            "10",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: no nmtest* account found to update (create test 08 first)",
        )
    http = client.request(
        "POST",
        f"/service/api/open/auth/account/update/{cfg.group_id}",
        json_body={
            "uuid": uuid,
            "password": f"Nm{_rand_suffix(8)}",
            "userGroupId": int(cfg.user_group_id)
            if cfg.user_group_id.isdigit()
            else cfg.user_group_id,
        },
    )
    http["request_body"] = sanitize(http.get("request_body"))
    ok = biz_ok(http)
    return record_from_http(
        "10",
        name,
        http=http,
        expected=expected,
        ok=ok,
        actual="Update call completed" if ok else "Update failed",
    )


def t11_disable_delete_account(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Disable/delete fixed account"
    endpoint = "DELETE /service/api/open/auth/account/delete/{groupId} (no disable API)"
    expected = "Delete removes account; disable endpoint is not documented"
    # Disable specifically is not documented — always note that.
    disable_note = "Disable/suspend API: NOT DOCUMENTED in API Manual V2.0.3"
    if not cfg.account_ready:
        return blocked(
            "11",
            name,
            endpoint=endpoint,
            expected=expected,
            reason=f"BLOCKED: missing credentials. {disable_note}",
            limitations=disable_note,
        )
    if not cfg.allow_mutations or not cfg.allow_delete:
        return blocked(
            "11",
            name,
            endpoint=endpoint,
            expected=expected,
            reason=(
                "BLOCKED: delete not enabled "
                "(need RUIJIE_ALLOW_MUTATIONS=1 and RUIJIE_ALLOW_DELETE=1). "
                + disable_note
            ),
            limitations=disable_note,
        )
    assert client is not None
    listing = client.request(
        "GET",
        f"/service/api/open/auth/account/getList/{cfg.group_id}",
        params={"start": 0, "pageSize": 50, "name": cfg.test_prefix},
    )
    body = listing.get("response") or {}
    lst = body.get("list") if isinstance(body, dict) else None
    names = []
    if isinstance(lst, list):
        for item in lst:
            if isinstance(item, dict):
                un = item.get("username")
                if isinstance(un, str) and un.startswith(cfg.test_prefix):
                    names.append(un)
    if not names:
        return blocked(
            "11",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: no nmtest* accounts available to delete",
            limitations=disable_note,
        )
    # Prefer documented DELETE; if it fails, record honestly (do not silently switch).
    target = names[:1]
    http = client.request(
        "DELETE",
        f"/service/api/open/auth/account/delete/{cfg.group_id}",
        json_body=target,
    )
    ok = biz_ok(http)
    return record_from_http(
        "11",
        name,
        http=http,
        expected=expected,
        ok=ok,
        actual="Delete attempt completed" if ok else "Delete failed",
        limitations=disable_note
        + "; manual docs also show POST example — method mismatch untested here if DELETE fails",
    )


def t12_online_clients(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Online clients"
    endpoint = "POST /logbizagent/logbiz/api/sta/sta_users (staType=currentUser)"
    expected = "List current online STAs for groupId"
    if not cfg.client_ready:
        return blocked(
            "12",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or RUIJIE_GROUP_ID",
        )
    assert client is not None
    http = client.request(
        "POST",
        "/logbizagent/logbiz/api/sta/sta_users",
        json_body={
            "groupId": int(cfg.group_id) if cfg.group_id.isdigit() else cfg.group_id,
            "pageSize": 20,
            "pageIndex": 0,
            "staType": "currentUser",
        },
    )
    ok = biz_ok(http)
    return record_from_http(
        "12",
        name,
        http=http,
        expected=expected,
        ok=ok,
        actual="sta_users currentUser call completed" if ok else "sta_users failed/denied",
        limitations="May require separate logbiz API permission grant",
    )


def t13_mac_info(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "MAC information"
    endpoint = "sta_users optional mac filter; current-user list mac field"
    expected = "MAC present on client records; optional mac filter works"
    if not cfg.client_ready:
        return blocked(
            "13",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or RUIJIE_GROUP_ID",
        )
    assert client is not None
    http = client.request(
        "POST",
        "/logbizagent/logbiz/api/sta/sta_users",
        json_body={
            "groupId": int(cfg.group_id) if cfg.group_id.isdigit() else cfg.group_id,
            "pageSize": 20,
            "pageIndex": 0,
            "staType": "currentUser",
        },
    )
    cur = client.request(
        "GET",
        "/service/api/open/v1/dev/user/current-user",
        params={"group_id": cfg.group_id, "page_index": 0, "page_size": 20},
    )
    ok = biz_ok(http) or biz_ok(cur)
    return TestResult(
        id="13",
        name=name,
        endpoint=endpoint,
        request={"sta_users": http.get("request_body"), "current_user": True},
        sanitized_response={
            "sta_users": truncate(http.get("response")),
            "current_user": truncate(cur.get("response")),
        },
        http_status={"sta_users": http.get("http_status"), "current_user": cur.get("http_status")},
        actual_behavior="Fetched client lists for MAC fields"
        if ok
        else "Client list calls failed",
        expected_behavior=expected,
        result=PASS if ok else FAIL,
        limitations="MAC filter against known MAC not exercised without live STA MAC",
    )


def t14_client_traffic(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Client traffic"
    endpoint = "sta_users wifiUp/Down; current-user flow*; voucher/account usedQuota"
    expected = "Traffic counters readable for online clients and/or entitlement usedQuota"
    if not cfg.client_ready:
        return blocked(
            "14",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or RUIJIE_GROUP_ID",
        )
    assert client is not None
    http = client.request(
        "POST",
        "/logbizagent/logbiz/api/sta/sta_users",
        json_body={
            "groupId": int(cfg.group_id) if cfg.group_id.isdigit() else cfg.group_id,
            "pageSize": 10,
            "pageIndex": 0,
            "staType": "currentUser",
        },
    )
    ok = biz_ok(http)
    return record_from_http(
        "14",
        name,
        http=http,
        expected=expected,
        ok=ok,
        actual="Client traffic fields fetch attempted",
        limitations="Units and voucher-code correlation not proven without controlled burn",
    )


def t15_historical_traffic(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Historical traffic"
    endpoint = "sta_users staType=onofflineUserHistory; optional flow/show/hour"
    expected = "History records returned; offline timing fields discoverable"
    if not cfg.client_ready:
        return blocked(
            "15",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or RUIJIE_GROUP_ID",
        )
    assert client is not None
    http = client.request(
        "POST",
        "/logbizagent/logbiz/api/sta/sta_users",
        json_body={
            "groupId": int(cfg.group_id) if cfg.group_id.isdigit() else cfg.group_id,
            "pageSize": 10,
            "pageIndex": 0,
            "staType": "onofflineUserHistory",
        },
    )
    extras = {}
    if cfg.test_sn:
        extras["flow_hour"] = client.request(
            "POST",
            "/logbizagent/logbiz/api/flow/show/hour",
            json_body={
                "sn": cfg.test_sn,
                "startDate": int(datetime.now(tz=timezone.utc).timestamp() * 1000)
                - 3600_000,
                "endDate": int(datetime.now(tz=timezone.utc).timestamp() * 1000),
            },
        )
    ok = biz_ok(http)
    return TestResult(
        id="15",
        name=name,
        endpoint=endpoint,
        request=http.get("request_body"),
        sanitized_response={
            "history": truncate(http.get("response")),
            "flow_hour": truncate((extras.get("flow_hour") or {}).get("response")),
        },
        http_status=http.get("http_status"),
        actual_behavior="History query completed" if ok else "History query failed",
        expected_behavior=expected,
        result=PASS if ok else FAIL,
        limitations="Per-customer billing CDR completeness still UNKNOWN even if call succeeds",
    )


def t16_connection_timing(cfg: Config, client: RuijieClient | None) -> TestResult:
    name = "Connection timing"
    endpoint = "onlineTime on STA/current-user; offline/end time via history"
    expected = "Start time present; end time fields identified in history schema"
    if not cfg.client_ready:
        return blocked(
            "16",
            name,
            endpoint=endpoint,
            expected=expected,
            reason="BLOCKED: missing credentials and/or RUIJIE_GROUP_ID",
            limitations="End-time field names not conclusively documented",
        )
    assert client is not None
    http = client.request(
        "POST",
        "/logbizagent/logbiz/api/sta/sta_users",
        json_body={
            "groupId": int(cfg.group_id) if cfg.group_id.isdigit() else cfg.group_id,
            "pageSize": 5,
            "pageIndex": 0,
            "staType": "currentUser",
        },
    )
    hist = client.request(
        "POST",
        "/logbizagent/logbiz/api/sta/sta_users",
        json_body={
            "groupId": int(cfg.group_id) if cfg.group_id.isdigit() else cfg.group_id,
            "pageSize": 5,
            "pageIndex": 0,
            "staType": "onofflineUserHistory",
        },
    )
    ok = biz_ok(http) or biz_ok(hist)
    return TestResult(
        id="16",
        name=name,
        endpoint=endpoint,
        request=None,
        sanitized_response={
            "current": truncate(http.get("response")),
            "history": truncate(hist.get("response")),
        },
        http_status={
            "current": http.get("http_status"),
            "history": hist.get("http_status"),
        },
        actual_behavior="Timing fields inspected if lists returned",
        expected_behavior=expected,
        result=PASS if ok else FAIL,
        limitations="Without payloads, end-time remains UNKNOWN",
    )


def t17_disconnect_client(cfg: Config, client: RuijieClient | None) -> TestResult:
    return blocked(
        "17",
        "Disconnect client",
        endpoint="n/a — no open API in Manual V2.0.3",
        expected="Force logout / kick STA via API",
        reason=(
            "BLOCKED: NOT DOCUMENTED — Ruijie Cloud API Reference Manual V2.0.3 does not "
            "document disconnect/kick/force-logout. Refusing to invent an endpoint."
        ),
        limitations="Cloud UI Client Disconnect is not a documented REST API",
    )


def t18_two_concurrent(cfg: Config, client: RuijieClient | None) -> TestResult:
    return blocked(
        "18",
        "Two concurrent devices",
        endpoint="Package noOfDevice / maxClients (behavioral)",
        expected="Third simultaneous device cannot stay online when concurrent=2",
        reason=(
            "BLOCKED: requires package configured with concurrent=2 plus three real "
            "Wi‑Fi clients authenticating on captive portal"
        ),
        limitations="API can only report maxClients/limitClients fields when credentials exist",
    )


def t19_voucher_exhaustion(cfg: Config, client: RuijieClient | None) -> TestResult:
    return blocked(
        "19",
        "Voucher exhaustion behavior",
        endpoint="Package quota + usedQuota / status (behavioral)",
        expected="Access becomes unusable when quota exhausted",
        reason=(
            "BLOCKED: requires tiny-quota test package, portal login, and real traffic "
            "burn until usedQuota hits limit"
        ),
        limitations="No voucher disable API to simulate exhaustion",
    )


def t20_account_expiration(cfg: Config, client: RuijieClient | None) -> TestResult:
    return blocked(
        "20",
        "Account expiration behavior",
        endpoint="Package Period + account status=3 (behavioral)",
        expected="Account unusable after subscription period",
        reason=(
            "BLOCKED: requires short-period package and waiting past activation-based Period "
            "on live network"
        ),
        limitations="Delete path may be usable for revocation after separate lab proof",
    )


def t21_reactivation(cfg: Config, client: RuijieClient | None) -> TestResult:
    return blocked(
        "21",
        "Reactivation after new payment/provisioning",
        endpoint="customerCreate / voucher create / account create|update",
        expected="New provision restores access after payment confirmation",
        reason=(
            "BLOCKED: depends on successful prior create + portal deny after expire/exhaust "
            "+ successful re-provision; needs credentials, mutations, and hardware"
        ),
        limitations="Compose after tests 03/08/19/20 pass in lab",
    )


TESTS: list[Callable[[Config, RuijieClient | None], TestResult]] = [
    t01_auth,
    t02_generate_voucher,
    t03_custom_voucher,
    t04_retrieve_voucher,
    t05_voucher_status,
    t06_voucher_quota,
    t07_voucher_expiration,
    t08_create_account,
    t09_retrieve_account,
    t10_update_account,
    t11_disable_delete_account,
    t12_online_clients,
    t13_mac_info,
    t14_client_traffic,
    t15_historical_traffic,
    t16_connection_timing,
    t17_disconnect_client,
    t18_two_concurrent,
    t19_voucher_exhaustion,
    t20_account_expiration,
    t21_reactivation,
]


def readiness(results: list[TestResult]) -> tuple[str, str]:
    """Return READY | PARTIALLY READY | BLOCKED and explanation."""
    by: dict[str, list[str]] = {PASS: [], FAIL: [], BLOCKED: []}
    for r in results:
        by.setdefault(r.result, []).append(r.id)

    passed = by.get(PASS, [])
    failed = by.get(FAIL, [])
    blocked_ids = by.get(BLOCKED, [])

    critical = {"01", "03", "04", "08", "09", "12", "17", "19", "20", "21"}
    critical_blocked = sorted(critical & set(blocked_ids))
    critical_failed = sorted(critical & set(failed))

    if not passed and blocked_ids and not failed:
        return (
            "BLOCKED",
            "No live API calls succeeded. Credentials and/or hardware prerequisites are missing; "
            f"all executable paths blocked ({len(blocked_ids)} BLOCKED). "
            "V1.5 live Ruijie integration cannot proceed until AppID/Secret, group/profile IDs, "
            "and lab network tests run successfully.",
        )

    if critical_blocked or critical_failed:
        return (
            "BLOCKED"
            if "01" in critical_blocked or "01" in critical_failed
            else "PARTIALLY READY",
            "Critical provisioning/enforcement tests are not green: "
            f"blocked={critical_blocked or '[]'} failed={critical_failed or '[]'}. "
            f"Passed={passed or '[]'}.",
        )

    if failed:
        return (
            "PARTIALLY READY",
            f"Some tests failed ({failed}); investigate before production enablement. Passed={passed}.",
        )

    # Even full API pass without hardware behavioral tests is not READY.
    behavioral = {"07", "17", "18", "19", "20", "21"}
    still = sorted(behavioral & set(blocked_ids))
    if still:
        return (
            "PARTIALLY READY",
            "API CRUD/read paths passed, but enforcement/hardware behaviors remain BLOCKED: "
            f"{still}.",
        )

    return (
        "READY",
        "All required lab tests passed including behavioral enforcement checks.",
    )


def main() -> int:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    client: RuijieClient | None = None
    results: list[TestResult] = []

    try:
        if cfg.auth_ready:
            client = RuijieClient(cfg)
        for fn in TESTS:
            # Auth first; subsequent tests need token when not purely blocked
            if fn is not t01_auth and client is not None and client.access_token is None:
                # If auth was configured but not yet run somehow, try once
                if results and results[0].id == "01" and results[0].result != PASS:
                    # keep going; later tests should self-block or fail honestly
                    pass
            if fn is t01_auth:
                r = fn(cfg, client)
                results.append(r)
                continue
            if client is not None and client.access_token is None and cfg.auth_ready:
                # auth test should have populated token; if not, later tests may still block/fail
                pass
            results.append(fn(cfg, client))
    finally:
        if client is not None:
            client.close()

    level, reason = readiness(results)
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = {
        "generated_at_utc": stamp,
        "cloud_url_configured": bool(cfg.cloud_url),
        "auth_env_present": cfg.auth_ready,
        "group_env_present": bool(cfg.group_id),
        "profile_env_present": bool(cfg.profile_id and cfg.user_group_id),
        "allow_mutations": cfg.allow_mutations,
        "allow_delete": cfg.allow_delete,
        "readiness": level,
        "readiness_reason": reason,
        "results": [r.to_dict() for r in results],
    }
    json_path = RESULTS_DIR / f"run_{stamp}.json"
    latest = RESULTS_DIR / "latest.json"
    json_path.write_text(json.dumps(out, indent=2))
    latest.write_text(json.dumps(out, indent=2))

    print(f"Wrote {json_path}")
    print(f"Readiness: {level}")
    print(reason)
    print("Results:")
    for r in results:
        print(f"  [{r.result}] {r.id} {r.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
