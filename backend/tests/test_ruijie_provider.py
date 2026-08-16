"""Ruijie Cloud provider tests — mocked transport only, never a live tenant.

Fixtures mirror the request/response examples in
`docs/v1.5/RUIJIE_API_NOTES.md` (API Reference Manual V2.0.3).
"""

from __future__ import annotations

import logging

import httpx
import pytest

from app.core.config import settings
from app.providers.network import (
    CapabilityDisabled,
    RecordingNetworkProvider,
    get_network_provider,
    reset_ruijie_provider,
)
from app.providers.network.ruijie import (
    RuijieAmbiguousWriteError,
    RuijieAuthError,
    RuijieClientConfig,
    RuijieCloudClient,
    RuijieCloudProvider,
    RuijieMutationsDisabled,
    RuijieNotConfigured,
    RuijieParameterError,
    RuijiePermissionError,
    RuijieProtocolError,
    RuijieTimeoutError,
    RuijieTransport,
    TransportConfig,
    format_voucher_code,
    is_documented_format,
)
from app.providers.network.ruijie.errors import RuijieCapabilityNotDocumented
from app.providers.network.ruijie.sanitize import redact_url, sanitize

TOKEN = "jJVmxTfIVok7D0ol5z9Q6oCMkHJPEERl"
REFRESHED_TOKEN = "REFRESHEDzzzzzzzzzzzzzzzzzzzzzzz"
APPID = "Tartestxxxxx"
SECRET = "Dartestxxxxx"
BASE = "https://cloud-as.example.test"


def ok(body: dict) -> httpx.Response:
    return httpx.Response(200, json=body)


def biz(code: int, msg: str = "") -> httpx.Response:
    return httpx.Response(200, json={"code": code, "msg": msg})


def token_body(token: str = TOKEN) -> dict:
    return {"code": 0, "msg": "OK.", "accessToken": token}


def voucher_row(code: str = "abcd-efgh", uuid: str = "v-1", status: int = 1) -> dict:
    return {
        "uuid": uuid,
        "codeNo": code,
        "status": str(status),
        "profileId": "66693400473348729256354243919059",
        "expiryTime": 1760000000000,
        "limitClients": 2,
        "currentClients": 0,
        "maxClients": 2,
        "quota": 10240,
        "usedQuota": 120,
    }


def account_row(username: str = "nmtest_1", uuid: str = "a-1", status: int = 2) -> dict:
    return {
        "uuid": uuid,
        "username": username,
        "password": "sup3rsecret",
        "status": status,
        "profileId": "p-1",
        "expiryTime": 1760000000000,
        "quotalimit": 0,
        "usedQuota": 55,
        "currentClients": 1,
        "maxClients": 2,
    }


class Recorder:
    """Collects every request the client makes, for assertions."""

    def __init__(self):
        self.calls: list[httpx.Request] = []

    def paths(self) -> list[str]:
        return [c.url.path for c in self.calls]

    def count(self, fragment: str) -> int:
        return sum(1 for p in self.paths() if fragment in p)


def build_client(handler, *, recorder: Recorder | None = None, **overrides) -> RuijieCloudClient:
    recorder = recorder or Recorder()

    def wrapped(request: httpx.Request) -> httpx.Response:
        recorder.calls.append(request)
        return handler(request)

    config = RuijieClientConfig(
        base_url=BASE,
        appid=APPID,
        secret=SECRET,
        group_id="1789",
        max_attempts=overrides.pop("max_attempts", 3),
        backoff_base=0,
        allow_mutations=overrides.pop("allow_mutations", True),
        allow_account_delete=overrides.pop("allow_account_delete", False),
        **overrides,
    )
    transport = RuijieTransport(
        config.transport_config(),
        client=httpx.Client(transport=httpx.MockTransport(wrapped)),
        sleep=lambda _seconds: None,
    )
    client = RuijieCloudClient(config, transport=transport)
    client._recorder = recorder  # test-only handle
    return client


def simple_handler(routes: dict[str, httpx.Response | list[httpx.Response]]):
    """Route by path fragment; a list is consumed one response per call."""
    state: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        for fragment, response in routes.items():
            if fragment in path:
                if isinstance(response, list):
                    index = state.get(fragment, 0)
                    state[fragment] = index + 1
                    chosen = response[min(index, len(response) - 1)]
                else:
                    chosen = response
                if isinstance(chosen, Exception):
                    raise chosen
                if callable(chosen):
                    return chosen(request)
                return chosen
        raise AssertionError(f"unexpected path {path}")

    return handler


AUTH_ROUTE = {"oauth20/client/access_token": ok(token_body())}


# --- authentication -------------------------------------------------------


def test_authenticate_success_and_token_is_reused():
    recorder = Recorder()
    client = build_client(
        simple_handler({**AUTH_ROUTE, "org/account/info": ok({"code": 0, "msg": "OK.", "data": {}})}),
        recorder=recorder,
    )
    client.health()
    client.health()

    assert recorder.count("access_token") == 1
    assert recorder.count("org/account/info") == 2


def test_authentication_failure_raises_auth_error():
    client = build_client(simple_handler({"access_token": biz(1009, "Login failed, cause: bad appid")}))
    with pytest.raises(RuijieAuthError) as err:
        client.health()
    assert err.value.code == 1009


def test_invalid_appid_is_auth_error():
    client = build_client(simple_handler({"access_token": biz(1, "Appid is invalid.")}))
    with pytest.raises(RuijieAuthError):
        client.authenticate()


def test_token_carried_as_query_param():
    recorder = Recorder()
    client = build_client(
        simple_handler({**AUTH_ROUTE, "org/account/info": ok({"code": 0, "msg": "OK."})}),
        recorder=recorder,
    )
    client.health()
    info = [c for c in recorder.calls if "org/account/info" in c.url.path][0]
    assert info.url.params["access_token"] == TOKEN


def test_expired_token_refreshes_and_retries_once():
    recorder = Recorder()
    handler = simple_handler(
        {
            "oauth20/client/access_token": ok(token_body()),
            "token/refresh": ok(token_body(REFRESHED_TOKEN)),
            "org/account/info": [biz(4, "Token is overdued."), ok({"code": 0, "msg": "OK."})],
        }
    )
    client = build_client(handler, recorder=recorder)

    response = client.health()

    assert response.code == 0
    assert recorder.count("token/refresh") == 1
    assert recorder.count("org/account/info") == 2
    retried = [c for c in recorder.calls if "org/account/info" in c.url.path][1]
    assert retried.url.params["access_token"] == REFRESHED_TOKEN


def test_refresh_rejection_falls_back_to_full_reauthentication():
    recorder = Recorder()
    handler = simple_handler(
        {
            "oauth20/client/access_token": ok(token_body(REFRESHED_TOKEN)),
            "token/refresh": biz(3, "Token is invalid."),
            "org/account/info": [biz(4, "Token is overdued."), ok({"code": 0, "msg": "OK."})],
        }
    )
    client = build_client(handler, recorder=recorder)
    client.health()
    assert recorder.count("access_token") == 2


def test_unauthorized_api_maps_to_permission_error():
    client = build_client(
        simple_handler({**AUTH_ROUTE, "sta/sta_users": biz(5, "Unauthorized API access.")})
    )
    with pytest.raises(RuijiePermissionError):
        client.list_online_clients()


def test_invalid_parameter_is_not_retried():
    recorder = Recorder()
    client = build_client(
        simple_handler({**AUTH_ROUTE, "voucher/getList": biz(2, "Parameter value is invalid.")}),
        recorder=recorder,
    )
    with pytest.raises(RuijieParameterError):
        client.list_vouchers()
    assert recorder.count("voucher/getList") == 1


# --- timeouts and retries -------------------------------------------------


def test_read_timeout_retries_up_to_limit_then_raises():
    recorder = Recorder()

    def handler(request: httpx.Request) -> httpx.Response:
        if "access_token" in request.url.path:
            return ok(token_body())
        raise httpx.ReadTimeout("slow", request=request)

    client = build_client(handler, recorder=recorder, max_attempts=3)
    with pytest.raises(RuijieTimeoutError) as err:
        client.list_vouchers()

    assert recorder.count("voucher/getList") == 3
    assert err.value.attempts == 3


def test_read_timeout_recovers_on_retry():
    recorder = Recorder()
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if "access_token" in request.url.path:
            return ok(token_body())
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ReadTimeout("slow", request=request)
        return ok({"code": 0, "msg": "OK.", "data": {"list": [voucher_row()], "count": 1}})

    client = build_client(handler, recorder=recorder)
    page = client.list_vouchers()

    assert len(page.items) == 1
    assert page.meta.attempts == 2


def test_transient_5xx_is_retried_for_reads():
    recorder = Recorder()
    client = build_client(
        simple_handler(
            {
                **AUTH_ROUTE,
                "voucher/getList": [
                    httpx.Response(502, text="bad gateway"),
                    ok({"code": 0, "msg": "OK.", "data": {"list": [], "count": 0}}),
                ],
            }
        ),
        recorder=recorder,
    )
    page = client.list_vouchers()
    assert page.items == []
    assert recorder.count("voucher/getList") == 2


def test_busy_code_25_is_retried_for_reads():
    recorder = Recorder()
    client = build_client(
        simple_handler(
            {
                **AUTH_ROUTE,
                "account/getList": [
                    biz(25, "running"),
                    ok({"code": 0, "msg": "OK.", "data": {"list": [account_row()]}}),
                ],
            }
        ),
        recorder=recorder,
    )
    page = client.list_accounts()
    assert recorder.count("account/getList") == 2
    assert page.items[0].username == "nmtest_1"


def test_connect_error_is_retried_even_for_writes():
    recorder = Recorder()
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if "access_token" in request.url.path:
            return ok(token_body())
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("refused", request=request)
        return ok({"code": 0, "msg": "OK."})

    client = build_client(handler, recorder=recorder)
    response = client.create_account(
        username="nmtest_2", password="pw", profile_id="p", user_group_id="u"
    )
    assert response.code == 0
    assert recorder.count("account/create") == 2


def test_write_timeout_is_ambiguous_and_not_retried():
    recorder = Recorder()

    def handler(request: httpx.Request) -> httpx.Response:
        if "access_token" in request.url.path:
            return ok(token_body())
        raise httpx.ReadTimeout("slow", request=request)

    client = build_client(handler, recorder=recorder)
    with pytest.raises(RuijieAmbiguousWriteError):
        client.create_account(
            username="nmtest_3", password="pw", profile_id="p", user_group_id="u"
        )
    assert recorder.count("account/create") == 1


def test_write_5xx_is_ambiguous_and_not_retried():
    recorder = Recorder()
    client = build_client(
        simple_handler({**AUTH_ROUTE, "account/create": httpx.Response(500, text="boom")}),
        recorder=recorder,
    )
    with pytest.raises(RuijieAmbiguousWriteError):
        client.create_account(
            username="nmtest_4", password="pw", profile_id="p", user_group_id="u"
        )
    assert recorder.count("account/create") == 1


# --- malformed responses --------------------------------------------------


def test_non_json_body_raises_protocol_error():
    client = build_client(
        simple_handler({**AUTH_ROUTE, "org/account/info": httpx.Response(200, text="<html>nope</html>")})
    )
    with pytest.raises(RuijieProtocolError):
        client.health()


def test_missing_code_field_raises_protocol_error():
    client = build_client(
        simple_handler({**AUTH_ROUTE, "org/account/info": ok({"msg": "OK."})})
    )
    with pytest.raises(RuijieProtocolError):
        client.health()


def test_non_numeric_code_raises_protocol_error():
    client = build_client(
        simple_handler({**AUTH_ROUTE, "org/account/info": ok({"code": "banana", "msg": ""})})
    )
    with pytest.raises(RuijieProtocolError):
        client.health()


def test_unrecognized_list_shape_raises_protocol_error():
    client = build_client(
        simple_handler({**AUTH_ROUTE, "voucher/getList": ok({"code": 0, "msg": "OK.", "surprise": 42})})
    )
    with pytest.raises(RuijieProtocolError):
        client.list_vouchers()


def test_token_response_without_access_token_raises_protocol_error():
    client = build_client(simple_handler({"access_token": ok({"code": 0, "msg": "OK."})}))
    with pytest.raises(RuijieProtocolError):
        client.authenticate()


# --- normalization --------------------------------------------------------


def test_voucher_rows_are_normalized_with_status_labels():
    client = build_client(
        simple_handler(
            {
                **AUTH_ROUTE,
                "voucher/getList": ok(
                    {
                        "code": 0,
                        "msg": "OK.",
                        "data": {"list": [voucher_row(status=3), voucher_row(code="ijkl-mnop", status=2)], "count": 2},
                    }
                ),
            }
        )
    )
    page = client.list_vouchers()
    assert [v.status_label for v in page.items] == ["expired", "in_use"]
    assert page.total == 2
    assert page.items[0].quota_raw == 10240
    assert page.meta.endpoint == "voucher.get_list"
    assert page.meta.request_id


def test_account_password_is_dropped_from_normalized_record():
    client = build_client(
        simple_handler(
            {**AUTH_ROUTE, "account/getList": ok({"code": 0, "msg": "OK.", "data": {"list": [account_row()]}})}
        )
    )
    page = client.list_accounts()
    account = page.items[0]
    assert account.status_label == "activated"
    assert "password" not in account.raw
    assert "sup3rsecret" not in str(account.raw)


def test_client_rows_accept_both_documented_field_families():
    sta = {"code": 0, "msg": "OK.", "data": {"list": [{"mac": "aa:bb", "userIp": "10.0.0.2", "wifiUp": 10, "wifiDown": 20}]}}
    current = {"code": 0, "msg": "OK.", "data": {"list": [{"mac": "cc:dd", "ip": "10.0.0.3", "flowUp": 1, "flowDown": 2}]}}
    client = build_client(
        simple_handler({**AUTH_ROUTE, "sta/sta_users": ok(sta), "dev/user/current-user": ok(current)})
    )
    assert client.list_online_clients().items[0].up_raw == 10
    assert client.list_current_users().items[0].ip == "10.0.0.3"


def test_sta_history_uses_documented_sta_type():
    recorder = Recorder()
    client = build_client(
        simple_handler({**AUTH_ROUTE, "sta/sta_users": ok({"code": 0, "msg": "OK.", "data": {"list": []}})}),
        recorder=recorder,
    )
    client.list_client_history()
    body = [c for c in recorder.calls if "sta_users" in c.url.path][0].read().decode()
    assert "onofflineUserHistory" in body


def test_health_carries_sync_metadata():
    client = build_client(simple_handler({**AUTH_ROUTE, "org/account/info": ok({"code": 0, "msg": "OK."})}))
    result = RuijieCloudProvider(client).health()
    assert result.ok
    sync = result.raw["sync"]
    assert sync["endpoint"] == "org.account_info"
    assert sync["attempts"] == 1
    assert sync["fetched_at"]


def test_voucher_paging_stops_on_short_page():
    recorder = Recorder()
    full = ok({"code": 0, "msg": "OK.", "data": {"list": [voucher_row(code=f"aaaa-{i:04d}") for i in range(2)]}})
    short = ok({"code": 0, "msg": "OK.", "data": {"list": [voucher_row(code="zzzz-9999")]}})
    client = build_client(
        simple_handler({**AUTH_ROUTE, "voucher/getList": [full, short]}), recorder=recorder
    )
    codes = [v.code for v in client.iter_vouchers(page_size=2)]
    assert codes == ["aaaa-0000", "aaaa-0001", "zzzz-9999"]
    assert recorder.count("voucher/getList") == 2


# --- mutation gating ------------------------------------------------------


def test_mutations_disabled_blocks_writes_without_any_http():
    recorder = Recorder()
    client = build_client(simple_handler(AUTH_ROUTE), recorder=recorder, allow_mutations=False)
    with pytest.raises(RuijieMutationsDisabled):
        client.create_account(username="x", password="p", profile_id="p", user_group_id="u")
    assert recorder.calls == []


def test_account_delete_needs_its_own_flag():
    recorder = Recorder()
    client = build_client(simple_handler(AUTH_ROUTE), recorder=recorder, allow_account_delete=False)
    with pytest.raises(RuijieMutationsDisabled):
        client.delete_accounts(names=["nmtest_1"])
    assert recorder.calls == []


def test_account_delete_allowed_when_both_flags_set():
    recorder = Recorder()
    client = build_client(
        simple_handler({**AUTH_ROUTE, "account/delete": ok({"code": 0, "msg": "OK."})}),
        recorder=recorder,
        allow_account_delete=True,
    )
    response = client.delete_accounts(names=["nmtest_1"])
    assert response.code == 0
    assert recorder.calls[-1].method == "DELETE"


# --- undocumented capabilities -------------------------------------------


@pytest.mark.parametrize(
    "call",
    [
        lambda c: c.kick_client(mac="aa:bb:cc:dd:ee:ff"),
        lambda c: c.delete_voucher(code="abcd-efgh"),
        lambda c: c.disable_voucher(code="abcd-efgh"),
        lambda c: c.disable_account(username="nmtest_1"),
        lambda c: c.reset_account(names=["nmtest_1"]),
    ],
)
def test_undocumented_capabilities_refuse_without_http(call):
    recorder = Recorder()
    client = build_client(simple_handler(AUTH_ROUTE), recorder=recorder)
    with pytest.raises(RuijieCapabilityNotDocumented) as err:
        call(client)
    assert "not documented" in str(err.value).lower()
    assert recorder.calls == []


def test_provider_kick_raises_capability_disabled():
    client = build_client(simple_handler(AUTH_ROUTE))
    with pytest.raises(CapabilityDisabled) as err:
        RuijieCloudProvider(client).kick_client(mac="aa:bb:cc:dd:ee:ff")
    assert err.value.capability == "ruijie.client_kick"


# --- voucher code formatting ---------------------------------------------


def test_formatter_produces_documented_format_and_is_stable():
    first = format_voucher_code("NetManager-Order-9931")
    assert is_documented_format(first)
    assert first == format_voucher_code("NetManager-Order-9931")
    assert is_documented_format(format_voucher_code("x", groups=3))


def test_custom_voucher_rejects_undocumented_code_format():
    client = build_client(simple_handler(AUTH_ROUTE))
    with pytest.raises(ValueError):
        client.create_custom_voucher(code="not_a_code", profile="p", user_group_id="u")


# --- provisioning idempotency --------------------------------------------


def existing_voucher_routes(code: str) -> dict:
    return {
        **AUTH_ROUTE,
        "voucher/getList": ok({"code": 0, "msg": "OK.", "data": {"list": [voucher_row(code=code)]}}),
    }


def test_create_voucher_skips_when_code_already_exists():
    recorder = Recorder()
    client = build_client(simple_handler(existing_voucher_routes("abcd-efgh")), recorder=recorder)
    result = RuijieCloudProvider(client).create_voucher(
        group_id="1789", custom_code="abcd-efgh", package_id="3862", profile_id="666934"
    )
    assert result.ok
    assert result.provider_ref == "v-1"
    assert "idempotent" in result.detail
    assert recorder.count("customerCreate") == 0


def test_create_voucher_creates_then_confirms():
    recorder = Recorder()
    empty = ok({"code": 0, "msg": "OK.", "data": {"list": []}})
    found = ok({"code": 0, "msg": "OK.", "data": {"list": [voucher_row(code="abcd-efgh")]}})
    client = build_client(
        simple_handler(
            {
                **AUTH_ROUTE,
                "voucher/customerCreate": ok({"code": 0, "msg": "OK."}),
                "voucher/getList": [empty, found],
            }
        ),
        recorder=recorder,
    )
    result = RuijieCloudProvider(client).create_voucher(
        group_id="1789", custom_code="abcd-efgh", package_id="3862", profile_id="666934"
    )
    assert result.ok and result.code == "abcd-efgh"
    assert result.raw["confirmed"] is True
    assert recorder.count("customerCreate") == 1


def test_verify_credential_confirms_an_existing_voucher():
    client = build_client(simple_handler(existing_voucher_routes("abcd-efgh")))
    result = RuijieCloudProvider(client).verify_credential(
        group_id="1789", auth_kind="voucher", code="abcd-efgh"
    )
    assert result.ok
    assert result.skipped is False
    assert result.provider_ref == "v-1"


def test_verify_credential_reports_a_missing_voucher_as_absent_not_unknown():
    empty = ok({"code": 0, "msg": "OK.", "data": {"list": []}})
    client = build_client(simple_handler({**AUTH_ROUTE, "voucher/getList": empty}))
    result = RuijieCloudProvider(client).verify_credential(
        group_id="1789", auth_kind="voucher", code="abcd-efgh"
    )
    assert result.ok is False
    assert result.skipped is False  # a definite "not there", so restoration must refuse


def test_verify_credential_rejects_an_expired_voucher():
    expired = ok(
        {"code": 0, "msg": "OK.", "data": {"list": [voucher_row(code="abcd-efgh", status=3)]}}
    )
    client = build_client(simple_handler({**AUTH_ROUTE, "voucher/getList": expired}))
    result = RuijieCloudProvider(client).verify_credential(
        group_id="1789", auth_kind="voucher", code="abcd-efgh"
    )
    assert result.ok is False
    assert "expired" in result.detail


def test_ambiguous_voucher_create_is_reconciled_not_retried():
    recorder = Recorder()
    empty = ok({"code": 0, "msg": "OK.", "data": {"list": []}})
    found = ok({"code": 0, "msg": "OK.", "data": {"list": [voucher_row(code="abcd-efgh")]}})
    state = {"list_calls": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if "access_token" in path:
            return ok(token_body())
        if "customerCreate" in path:
            raise httpx.ReadTimeout("slow", request=request)
        if "voucher/getList" in path:
            state["list_calls"] += 1
            return empty if state["list_calls"] == 1 else found
        raise AssertionError(path)

    client = build_client(handler, recorder=recorder)
    result = RuijieCloudProvider(client).create_voucher(
        group_id="1789", custom_code="abcd-efgh", package_id="3862", profile_id="666934"
    )
    assert result.ok
    assert "reconciled" in result.detail
    assert recorder.count("customerCreate") == 1


def test_ambiguous_voucher_create_without_evidence_raises():
    empty = ok({"code": 0, "msg": "OK.", "data": {"list": []}})

    def handler(request: httpx.Request) -> httpx.Response:
        if "access_token" in request.url.path:
            return ok(token_body())
        if "customerCreate" in request.url.path:
            raise httpx.ReadTimeout("slow", request=request)
        return empty

    client = build_client(handler)
    with pytest.raises(RuijieAmbiguousWriteError):
        RuijieCloudProvider(client).create_voucher(
            group_id="1789", custom_code="abcd-efgh", package_id="3862", profile_id="666934"
        )


def test_create_fixed_account_is_idempotent():
    recorder = Recorder()
    client = build_client(
        simple_handler(
            {**AUTH_ROUTE, "account/getList": ok({"code": 0, "msg": "OK.", "data": {"list": [account_row("nmtest_1")]}})}
        ),
        recorder=recorder,
    )
    result = RuijieCloudProvider(client).create_fixed_account(
        group_id="1789", username="nmtest_1", password="pw", package_id="u", profile_id="p"
    )
    assert result.ok and result.provider_ref == "a-1"
    assert recorder.count("account/create") == 0


def test_create_voucher_requires_plan_binding_ids():
    client = build_client(simple_handler(AUTH_ROUTE))
    with pytest.raises(ValueError):
        RuijieCloudProvider(client).create_voucher(group_id="1789", custom_code="abcd-efgh")


# --- secret hygiene -------------------------------------------------------


def test_secrets_are_never_written_to_logs(caplog):
    caplog.set_level(logging.DEBUG, logger="app.providers.ruijie")
    client = build_client(simple_handler({**AUTH_ROUTE, "org/account/info": ok({"code": 0, "msg": "OK."})}))
    client.health()

    text = "\n".join(record.getMessage() for record in caplog.records)
    assert text
    assert TOKEN not in text
    assert SECRET not in text
    assert APPID not in text


def test_url_and_payload_redaction():
    url = f"{BASE}/service/api/org/account/info?access_token={TOKEN}&tenantId=209"
    redacted = redact_url(url)
    assert TOKEN not in redacted
    assert "tenantId=209" in redacted

    cleaned = sanitize({"appid": APPID, "secret": SECRET, "groupId": "1789"})
    assert APPID not in str(cleaned)
    assert SECRET not in str(cleaned)
    assert cleaned["groupId"] == "1789"


# --- factory --------------------------------------------------------------


def test_no_ruijie_urls_outside_the_provider_package():
    """ARCHITECTURE §4.2: only the provider package may know Ruijie URLs."""
    import pathlib

    app_dir = pathlib.Path(__file__).resolve().parents[1] / "app"
    provider_pkg = app_dir / "providers" / "network" / "ruijie"
    offenders = []
    for path in app_dir.rglob("*.py"):
        if provider_pkg in path.parents:
            continue
        text = path.read_text(encoding="utf-8")
        if "ruijienetworks.com" in text or "/service/api/" in text or "logbizagent" in text:
            # config.py holds the operator-configurable base URL default only.
            if path.name == "config.py" and "/service/api/" not in text:
                continue
            offenders.append(str(path.relative_to(app_dir)))
    assert offenders == [], f"Ruijie URLs leaked outside the provider package: {offenders}"


def test_factory_returns_recording_provider_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "RUIJIE_ENABLED", False)
    reset_ruijie_provider()
    assert isinstance(get_network_provider(db=None), RecordingNetworkProvider)


def test_factory_refuses_to_fake_when_enabled_but_unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "RUIJIE_ENABLED", True)
    monkeypatch.setattr(settings, "RUIJIE_APPID", "")
    monkeypatch.setattr(settings, "RUIJIE_SECRET", "")
    reset_ruijie_provider()
    with pytest.raises(RuijieNotConfigured):
        get_network_provider(db=None)
    reset_ruijie_provider()
