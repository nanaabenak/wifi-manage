# Ruijie Cloud Provider — Implementation Notes

**Status:** Implemented (Agent 9), **not verified against a live tenant**.
Related: [`RUIJIE_API_NOTES.md`](./RUIJIE_API_NOTES.md), [`RUIJIE_CAPABILITY_MATRIX.md`](./RUIJIE_CAPABILITY_MATRIX.md), [`RUIJIE_VERIFICATION.md`](./RUIJIE_VERIFICATION.md), [`ARCHITECTURE.md`](./ARCHITECTURE.md) §4.3.

This layer exists so the rest of NetManager never speaks Ruijie. It does not
implement the subscription lifecycle: nothing here decides when to provision,
expire, or revoke.

---

## 1. Layout

```text
backend/app/providers/network/
  base.py                 # ProviderError, CapabilityDisabled, NetworkAccessProvider
  factory.py              # picks recording vs live provider
  recording.py            # outbox intents when RUIJIE_ENABLED=false
  ruijie/
    endpoints.py          # every documented URL, with manual section refs
    transport.py          # timeouts, retries, structured logging
    tokens.py             # access token acquire / refresh / expiry
    client.py             # one method per documented endpoint
    provider.py           # NetworkAccessProvider adapter + idempotency
    models.py             # normalized records + SyncMeta
    errors.py             # normalized error taxonomy
    capabilities.py       # refusals for undocumented capabilities
    voucher_code.py       # xxxx-xxxx formatter
    sanitize.py           # redaction
```

`tests/test_ruijie_provider.py::test_no_ruijie_urls_outside_the_provider_package`
enforces the layering rule: no Ruijie URL may appear anywhere else in `app/`.

## 2. Implemented operations (documented endpoints only)

| Capability | Method | Manual |
| --- | --- | --- |
| Authentication | `authenticate()` / automatic | §2.1.1 |
| Token refresh | `TokenManager.refresh()` | §2.1.2 |
| Health / tenant probe | `health()` | §2.1.3 |
| Network groups | `list_network_groups()` | §2.2.1 |
| Packages (user groups) | `list_user_groups()` | §2.7.1 |
| Voucher create (Ruijie code) | `create_vouchers()` | §2.3.1 |
| Voucher create (custom code) | `create_custom_voucher()` | §2.3.2 |
| Voucher list / status / quota | `list_vouchers()`, `iter_vouchers()`, `find_voucher_by_code()` | §2.3.3 |
| Account create | `create_account()` | §2.4.1 |
| Account delete | `delete_accounts()` | §2.4.2 |
| Account list / lookup | `list_accounts()`, `find_account()` | §2.4.3 |
| Account update | `update_account()` | §2.4.4 |
| Account counters | `account_status_summary()` | §2.4.6 |
| Online clients | `list_online_clients()` | §2.5.1 (`currentUser`) |
| Client history | `list_client_history()` | §2.5.1 (`onofflineUserHistory`) |
| Current client info | `list_current_users()` | §3.0 |
| Device traffic trend | `get_device_flow_hour()` | §2.6.2 |

## 3. Refused capabilities (no endpoint exists)

These raise `RuijieCapabilityNotDocumented` **before any HTTP call**:
`client_kick`, `voucher_disable`, `voucher_delete`, `account_disable`,
`account_reset`, `package_create`, `voucher_quota_update`, `mac_unbind`,
`blocklist`.

`RuijieCloudProvider.kick_client()` raises `CapabilityDisabled("ruijie.client_kick")`
so existing services keep their vendor-neutral handling. NetManager can mark a
device `disconnect_requested`, but it must not claim the client was kicked.

A `customerCreate` parameter error (code 2) is deterministic — nothing was
created — so it surfaces as `CustomCodeRejected`, letting the caller fall back to
a Ruijie-generated code without learning anything Ruijie-specific
([`PROVISIONING.md`](./PROVISIONING.md) §3).

## 4. Reliability

**Timeouts** — separate connect (`RUIJIE_CONNECT_TIMEOUT_SECONDS`, 5s) and total
(`RUIJIE_TIMEOUT_SECONDS`, 15s) budgets.

**Retries** — exponential backoff with jitter, `RUIJIE_MAX_ATTEMPTS` (3). The
policy is asymmetric because Ruijie documents no uniqueness or collision
behavior for creates:

| Situation | Read | Write |
| --- | --- | --- |
| Connect failure (never sent) | retry | retry |
| Read timeout after send | retry | `RuijieAmbiguousWriteError` |
| HTTP 5xx | retry | `RuijieAmbiguousWriteError` |
| Code 7 (execute timeout), 25 (running) | retry | raise |
| Code 4 (token expired) | refresh + retry once | refresh + retry once (call was rejected, not executed) |
| Codes 1, 2, 3, 5, 1009 | raise | raise |

**Idempotency** — provisioning reads before it writes. `create_voucher` with a
custom code looks the code up first and skips the create if it exists;
`create_fixed_account` does the same by username (§2.4.3 documents a `name`
filter). After an ambiguous write the resource is read back, and the operation
only reports success if the resource is actually there. Voucher lookup has to
page (§2.3.3 documents no code filter), which is the cost of that guarantee.

**Error normalization** — every failure is a `RuijieError` subclass carrying
`code`, `http_status`, `endpoint`, `request_id`, and `attempts`. `RuijieError`
derives from the vendor-neutral `ProviderError`, so services catch that instead
of importing Ruijie internals.

**Structured logging** — one record per attempt on logger
`app.providers.ruijie` with `request_id`, endpoint, method, attempt,
HTTP status, business code, and duration. URLs are logged without query strings
and payloads pass through `sanitize()`; tokens, AppID, secret, and account
passwords never reach the logs. Account passwords are also stripped from
normalized records, because §2.4.3 returns them in cleartext.

**Synchronization metadata** — every read carries `SyncMeta`
(endpoint, request_id, `fetched_at`, attempts, duration, page index/size,
total), so persisted state can always be traced to the call that produced it.

## 5. Configuration (environment only, never in source)

| Variable | Default | Purpose |
| --- | --- | --- |
| `RUIJIE_ENABLED` | `false` | Recording provider vs live provider |
| `RUIJIE_CLOUD_URL` | `https://cloud-as.ruijienetworks.com` | Regional prefix |
| `RUIJIE_APPID` / `RUIJIE_SECRET` | empty | Issued by Ruijie on application |
| `RUIJIE_GROUP_ID` | empty | Default network group |
| `RUIJIE_TENANT_ID` | empty | Sent only when set (UNKNOWN #2) |
| `RUIJIE_ALLOW_MUTATIONS` | `false` | Master switch for all writes |
| `RUIJIE_ACCOUNT_DELETE_REVOKE` | `false` | Extra switch for account deletion |
| `RUIJIE_TIMEOUT_SECONDS` / `RUIJIE_CONNECT_TIMEOUT_SECONDS` | 15 / 5 | Timeouts |
| `RUIJIE_MAX_ATTEMPTS` / `RUIJIE_RETRY_BACKOFF_SECONDS` | 3 / 0.5 | Retry budget |

Writes are off by default because no operation in the capability matrix is
marked VERIFIED. With `RUIJIE_ENABLED=true` and credentials missing, the factory
raises rather than falling back to the recording provider — silently degrading
from live sync to fake data is forbidden by `AGENT_RULES.md`.

## 6. Tests

`backend/tests/test_ruijie_provider.py` (48 cases, `httpx.MockTransport`, no
network): successful requests, business failures (codes 1, 2, 5, 25, 1009),
authentication failure, token expiry with refresh-and-retry, refresh rejection
falling back to re-authentication, read/write timeouts, transient 5xx, connect
errors, malformed responses (non-JSON, missing `code`, non-numeric `code`,
unrecognized list shape), retry counting, mutation gating, refusal of
undocumented capabilities, idempotent create paths, ambiguous-write
reconciliation, redaction, paging, and the layering guard.

## 7. Still blocked

Unchanged from [`RUIJIE_VERIFICATION.md`](./RUIJIE_VERIFICATION.md) — 21 live
tests are BLOCKED. This layer is code, not proof. Before `RUIJIE_ALLOW_MUTATIONS`
is enabled anywhere real:

1. AppID/Secret issued and token grant confirmed (blocker 1).
2. `customerCreate` accepts NetManager's formatted codes; collision behavior
   observed (blocker 2). The formatter's charset choice is a guess the manual
   does not constrain.
3. Packages created in the Cloud UI with quota, period, and concurrent = 2
   (blocker 3).
4. Whether `tenantId` is required (UNKNOWN #2).
5. Whether `sta_users` works with the same grant as the voucher APIs (blocker 9).
6. Whether account delete drops live sessions, and DELETE vs POST (blocker 6).
7. Quota and traffic counter units before any of it feeds billing (blocker 11).
