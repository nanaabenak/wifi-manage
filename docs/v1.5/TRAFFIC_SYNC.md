# NetManager V1.5 — Client & Traffic Synchronization

**Status:** Implemented (Agent 11).
**Scope:** automated Ruijie client/traffic sync, MAC → subscription mapping, usage
aggregation, and the background job architecture. Enforcement is **not** part of this.
Related: [`RUIJIE_PROVIDER.md`](./RUIJIE_PROVIDER.md), [`PROVISIONING.md`](./PROVISIONING.md),
[`RUIJIE_CAPABILITY_MATRIX.md`](./RUIJIE_CAPABILITY_MATRIX.md).

---

## 1. The mapping problem

Ruijie reports traffic per **MAC**. NetManager bills per **subscription**. Nothing in the
Ruijie payload says "this MAC belongs to customer 42", so `services/usage_sync.py` owns the
translation:

```text
Ruijie STA row (mac, userIp, userName, wifiUp/wifiDown)
  → NetManager device      subscription_devices.mac_normalized
  → NetManager customer    device → subscription → customer
  → active subscription    the customer's current attributable subscription
  → usage                  usage_snapshots + subscriptions.used_mb
```

Resolution order, strongest evidence first:

| # | Path | How | Result |
| --- | --- | --- | --- |
| 1 | Portal identity | `userName` matches `subscription_credentials.provider_code` / `display_code` | `matched_by=credential` |
| 2 | Known MAC | `subscription_devices.mac_normalized` | `matched_by=device_mac` |
| 3 | MAC binding inventory | `provider_resources` where `resource_kind='mac'` | `matched_by=provider_resource` |
| 4 | Nothing matched | — | stored unattributed |

Because a renewal creates a new subscription row while the customer keeps the same laptop,
paths 2 and 3 resolve to the **customer**, then to that customer's current subscription
(`active`, `pending_provision`, or `quota_exhausted`). MAC normalization is lowercase with
separators stripped — the same rule as the V1.00 usage calculator, so both paths agree.

**Unattributed traffic is never guessed.** Rows that resolve to nobody are stored with
`subscription_id = NULL` and surfaced at `GET /api/v1/admin/traffic/unattributed`, mirroring
the V1.00 "unmatched traffic" queue. Verification test 13 (STA → credential correlation) is
still BLOCKED, so path 1 may simply not be available on a real tenant; the job records how
often each path was used.

## 2. What is synchronized

`sync_clients_and_traffic()` pages through the provider's online client list
(`RUIJIE_SYNC_PAGE_SIZE`, capped by `RUIJIE_SYNC_MAX_PAGES`) and for each row:

- upserts the device (MAC, IP, online status, last seen, raw provider payload);
- stores the counter sample as an append-only `subscription_traffic_records` row;
- leaves `traffic_logs` (V1.00) untouched.

Device upsert during sync does **not** enforce the two-device limit. Ruijie reports which
devices are actually online, and refusing to record a third would hide reality rather than
enforce anything — enforcement is a later agent.

### Duplicate prevention

`sync_fingerprint = sha256(source | mac | session_key | up | down | total)`, unique in the
database. Re-polling an unchanged session produces the same fingerprint and is counted as a
duplicate instead of inserted. `session_key` comes from `onlineTime` and is also stored in
`provider_ref` so aggregation can group by session.

### Counter units (open blocker)

`wifiUp`/`wifiDown` units are undocumented (`RUIJIE_API_NOTES.md` UNKNOWN #9). With
`RUIJIE_TRAFFIC_UNIT=unknown` (the default) samples are still stored raw — the payload keeps
`counters_raw` and a `units_unverified` flag — but they convert to **0 MB** and are counted
as rejected. NetManager will not invent a unit and bill customers on the guess. After lab
verification set `bytes`, `kb`, `mb`, or `gb`.

## 3. Usage aggregation

STA counters are **cumulative within a session**, so usage takes the highest sample per
`(MAC, session)` and sums those — summing every poll would multiply usage by the poll count.

```text
device A  session 1  peak 3072 MB ┐
device B  session 2  peak 2048 MB ┘→ subscription usage 5120 MB (3 GB + 2 GB = 5 GB)
```

`apply_usage()` writes each device's total to `subscription_devices.total_traffic_mb` and,
when the subscription total changes, records a `usage_snapshots` row with source
`sta_counters` (which updates `subscriptions.used_mb` through the existing usage service).

Customers see the split at `GET /api/v1/usage/subscription/{id}/breakdown`; the summary
endpoint now reports the real `live_sync_enabled` flag and `last_synced_at` instead of a
hardcoded `false`.

## 4. Background jobs

```text
backend/app/jobs/
  base.py                # run_job + job_runs accounting, status queries
  scheduler.py           # daemon-thread interval loop, started from the app lifespan
  handlers/sta_sync.py   # ruijie_sta_sync
```

The scheduler runs in the API process but independently of any request, so synchronization
continues whether or not a customer has a browser open. It only starts when
`WORKER_ENABLED=true`, and the interval (`STA_SYNC_SECONDS`) is read on every tick so it can
be retuned without a restart. A DB-backed loop is deliberate: `ARCHITECTURE.md` §4.6 calls
for `job_runs` + `provider_outbox` before introducing a broker.

Every run writes a `job_runs` row containing:

| Recorded | Column / meta key |
| --- | --- |
| Last attempt | `started_at` (+ `status`) |
| Last successful sync | latest `started_at` where `status='succeeded'` |
| Records processed | `rows_touched`, `meta.records_processed` |
| Records rejected | `meta.records_rejected` with a `meta.reasons` breakdown |
| Failures | `status='failed'` + `error_message` |
| Duration | `meta.duration_ms` |

Handlers never raise into the scheduler: a provider failure is a recorded failed run, and a
disabled capability is a recorded **skip** with `meta.skipped_reason`, so an operator can
tell "the job is alive and refusing" from "the job is dead".

Admin API:

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/admin/jobs` | Per-job status: last attempt, last success, failures, counters |
| `GET /api/v1/admin/jobs/runs?job_name=&limit=` | Recent run history |
| `POST /api/v1/admin/jobs/{job_name}/run` | Trigger a run now (recorded like any other) |
| `GET /api/v1/admin/jobs/config` | Effective flags, interval, and unit verification state |
| `GET /api/v1/admin/traffic/unattributed` | Samples whose MAC matched no subscription |

## 5. Manual import stays the fallback

The V1.00 CSV/XLSX pipeline (`uploads` → `import_service` → `traffic_matcher` →
`traffic_logs` → voucher recalculation) is **unchanged**. Live sync writes only to
`subscription_traffic_records`.

`recompute_usage_from_import(db, subscription)` computes subscription usage from
`traffic_logs` by reusing the V1.00 `calculate_mac_usage_mb()` over the subscription's device
MACs (filtered from `starts_at`), and records an `import_mac_sum` snapshot. The two paths use
the same MAC normalization so they can be reconciled rather than drifting.

While live sync is off — the current default — the import remains the usage source, and the
customer-facing summary says so instead of implying live measurement.

## 6. Configuration

| Variable | Default | Effect |
| --- | --- | --- |
| `WORKER_ENABLED` | `false` | Starts the interval scheduler |
| `STA_SYNC_SECONDS` | `120` | Sync interval, re-read every tick |
| `RUIJIE_ENABLED` | `false` | Live provider instead of the recording stub |
| `RUIJIE_LIVE_STA_SYNC` | `false` | Capability gate for client/traffic reads |
| `RUIJIE_SYNC_PAGE_SIZE` / `RUIJIE_SYNC_MAX_PAGES` | `100` / `20` | Paging bounds |
| `RUIJIE_TRAFFIC_UNIT` | `unknown` | Counter unit; `unknown` stores raw and bills 0 |

## 7. Tests

`backend/tests/test_usage_sync.py` (20 tests, provider faked at the `NetworkAccessProvider`
seam) covers: new MAC, existing MAC, credential-based mapping, renewal MAC following the
current subscription, unknown MAC, unknown portal identity, multi-device aggregation,
cumulative-counter safety, duplicate samples, per-device breakdown, missing MAC / missing
counters / malformed rows, unverified units, paging, job run accounting, sync failure,
timeout leaving prior usage intact, retry after failure, disabled-capability skip,
scheduler interval configuration, manual import fallback, and isolation of `traffic_logs`
from live sync. `tests/test_v15_api.py` covers the admin job endpoints and authorization.

## 8. Blockers and limits

1. Everything here is exercised against mocks. Verification tests 12–16 remain **BLOCKED** —
   no AppID, no live tenant.
2. Counter units, MAC format (colon vs dotted), and STA → credential correlation must be
   captured in the lab before `RUIJIE_TRAFFIC_UNIT` or usage billing can be trusted.
3. Connection end times are not derived: no offline timestamp field is documented
   (blocker 15), so `device_sessions` are not closed from history rows.
4. `flow/show/hour` is per gateway SN, not per MAC, so it is not used as a billing ledger.
5. No enforcement: quota exhaustion still only marks NetManager state (existing behaviour),
   and nothing is revoked or kicked.
