# NetManager V1.5 — Database Design

**Status:** Implemented (schema + Alembic + DB tests).  
**Engine:** PostgreSQL (dev Docker / prod Supabase); SQLite remains supported for V1.00 local boot via `create_all`.  
**Principle:** Additive tables; do not wipe V1.00 `traffic_logs` / `vouchers` / `admin_users`.

Related: [`ARCHITECTURE.md`](./ARCHITECTURE.md), [`DATABASE_MIGRATIONS.md`](./DATABASE_MIGRATIONS.md), [`INFRASTRUCTURE.md`](./INFRASTRUCTURE.md).

**Alembic head:** `b3f1c07d2a45` (`backend/alembic/versions/`).

---

## 1. Entity overview

```text
customers ──┬── payments ──┬── owner_obligations ── payout_allocations ── owner_payouts
            ├── subscriptions ──┬── subscription_credentials
            │                   ├── provider_resources
            │                   ├── subscription_devices / device_sessions
            │                   ├── usage_snapshots
            │                   └── subscription_traffic_records
            ├── notifications
            └── (audit via audit_events)

plans ── plan_ruijie_bindings

provider_outbox / audit_events / job_runs / payment_webhook_events

V1.00: admin_users, vouchers, traffic_logs, clients, devices, upload_history, settings
```

---

## 2. Identity & auth

### 2.1 `customers` (new)

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| email | unique | login |
| phone | nullable unique | |
| password_hash | | bcrypt |
| full_name | | |
| status | | `active` \| `disabled` |
| created_at / updated_at | | |

Independent of Ruijie identity.

### 2.2 `admin_users` (existing)

Unchanged. Optionally add finer permissions later; V1.5 uses `role=admin`.

---

## 3. Catalog

### 3.1 `plans`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| code | unique | stable SKU |
| name | | |
| description | | |
| service_type | | `voucher` \| `account` |
| price_amount | DECIMAL/Numeric | GHS |
| currency | | `GHS` |
| quota_mb | nullable | null ⇒ unlimited (account plans) |
| validity_hours | int | subscription wall duration |
| max_devices | int | default **2** |
| allow_custom_voucher_code | bool | UI gate |
| is_published | bool | customer catalog visibility |
| is_active | bool | **implementation:** soft-disable without unpublishing |
| sort_order | int | |
| created_at / updated_at | | |

Check: voucher ⇒ `quota_mb > 0`; account ⇒ `quota_mb IS NULL`.

### 3.2 `plan_ruijie_bindings`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| plan_id | FK plans unique | one binding per plan |
| ruijie_group_id | | Cloud network group |
| ruijie_user_group_id | | package id |
| ruijie_profile_id | | auth profile UUID |
| notes | | |

---

## 4. Subscriptions & credentials

### 4.1 `subscriptions`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| customer_id | FK | |
| plan_id | FK | |
| service_type | | denormalized |
| status | | lifecycle below |
| starts_at / ends_at | nullable | |
| quota_mb | nullable | snapshot |
| used_mb | | NetManager tracked |
| remaining_mb | nullable | **implementation:** derived via `sync_remaining()`; null if unlimited |
| max_devices | | snapshot (2) |
| payment_id | FK nullable | circular FK with payments (use_alter) |
| renewed_from_subscription_id | FK nullable | append-only renewals |
| provider | | `ruijie` \| `none` |
| provider_status | | unprovisioned…failed |
| last_error | | sanitized |
| created_at / updated_at | | |

**Status lifecycle**

```text
draft → pending_payment → pending_provision → active
  → quota_exhausted | expired | revoked
```

Enforcement adds no tables ([`ENFORCEMENT.md`](./ENFORCEMENT.md)). It moves `status` to `quota_exhausted`/`expired`, uses `provider_status` to distinguish a confirmed network revoke (`revoked`) from one that is only intended (`revoke_pending`, the normal outcome for vouchers), records the reasons in `audit_events` (`subscription.enforced`), and records each scan in `job_runs`. `renewed_from_subscription_id` links a renewal to the subscription it replaces.

### 4.2 `subscription_credentials`

Unchanged from original design (`auth_kind`, `display_code`, `provider_code`, Fernet `secret_encrypted`, custom-code fields).

### 4.3 `provider_resources` (**implementation addition**)

Explicit Ruijie resource inventory (complements credentials):

| Column | Notes |
| --- | --- |
| resource_kind | `voucher` \| `account` \| `client` \| `mac` |
| provider_ref / mac_normalized | |
| provision_status | pending…failed |
| sync_status | never \| ok \| stale \| error |
| last_synced_at / last_error / payload | |

Unique `(subscription_id, resource_kind, provider_ref)`.

---

## 5. Devices & sessions

### 5.1 `subscription_devices`

As designed, plus **implementation** fields: `device_type`, `connected_at`, `disconnected_at`.

Unique `(subscription_id, mac_normalized)`. Two-concurrent-online rule enforced in app helpers (`can_mark_device_online`); not a DB CHECK (package concurrent=2 is ops/binding).

### 5.2 `device_sessions`

Append-only session history — unchanged.

---

## 6. Usage & traffic

### 6.1 `usage_snapshots`

Unchanged.

### 6.2 `subscription_traffic_records` (**implementation addition**)

Raw V1.5 traffic samples (Ruijie sync / import). **Never delete** after computing usage.

| Column | Notes |
| --- | --- |
| mac_normalized, recorded_at | |
| upload_mb / download_mb / total_mb | |
| provider_source | ruijie_sta \| ruijie_used \| import \| manual |
| provider_ref / sync_batch_id | `provider_ref` holds the STA **session key** (`onlineTime`); usage groups by (MAC, session) |
| sync_fingerprint | **unique** — `sha256(source\|mac\|session\|up\|down\|total)`, so re-polling an unchanged session cannot insert twice |
| raw JSON | Provider row; carries `counters_raw` + `units_unverified` while `RUIJIE_TRAFFIC_UNIT=unknown` |

`subscription_id` is nullable on purpose: a MAC that resolves to no subscription is stored unattributed for admin review rather than guessed onto an account. Aggregation takes the **max** sample per (MAC, session) because STA counters are cumulative — see [`TRAFFIC_SYNC.md`](./TRAFFIC_SYNC.md).

V1.00 `traffic_logs` remains for admin import path (fingerprint unique preserved).

---

## 7. Payments

### 7.1 `payments`

Channel-agnostic lifecycle (see [`PAYMENT_STATE.md`](./PAYMENT_STATE.md)):

`pending` → `processing` → `verified` → `provisioning` → `completed`, plus
`rejected` / `failed` / `provisioning_failed`.

| Column | Notes |
| --- | --- |
| `transaction_reference` | **unique, required** — idempotent create key across channels |
| `idempotency_key` | **unique** — secondary client-supplied key |
| `status_changed_at` | last transition timestamp |
| `confirmed_at` | set when entering `verified` |
| `subscription_id` | nullable link; VERIFIED does not imply ACTIVE |
| `paystack_reference` / `manual_reference` | channel-specific optional fields |

JSON column stored as `metadata` (ORM attr `metadata_json`). Alembic:
`c8e4a91b3d70`.

### 7.2 `payment_webhook_events`

Raw webhook store with `signature_ok`, `processed_at`, unique `(provider, event_id)`.

---

## 8. Owner accounting ledger

Do **not** use `payments.owner_paid boolean`.

Implemented: `owner_obligations`, `owner_payouts`, `payout_allocations` with FIFO helper `allocate_payout_fifo()` (rejects overpayment). Unique `(payout_id, obligation_id)`.

`ledger_entries` double-entry mirror: **deferred** (optional later).

---

## 9. Integration infrastructure

`provider_outbox` (unique `dedupe_key`), `audit_events`, `notifications`, `job_runs` — implemented.

`job_runs` is the operational record for background work: `started_at` (last attempt), latest `succeeded` row (last successful sync), `rows_touched`, and a `meta` payload holding `duration_ms`, `records_processed`, `records_rejected`, the rejection `reasons` breakdown, and `skipped_reason` when a capability flag is off.

**`app_settings`:** Not a separate table. V1.00 `settings` remains the key-value store; secrets stay in env.

---

## 10. Indexes (essential)

Delivered in Alembic revision (payments, subscriptions, devices, obligations, allocations, outbox, notifications, traffic fingerprints, etc.).

---

## 11. Migration strategy

1. Alembic baseline + V1.5 in one revision `7a2ab4aff0a5`; auth tables in `b3f1c07d2a45`; payment state machine in `c8e4a91b3d70`.
2. Follow [`DATABASE_MIGRATIONS.md`](./DATABASE_MIGRATIONS.md) for local PG / Supabase.
3. Never drop `traffic_logs` / legacy voucher columns without backup.
4. `subscription_credentials.secret_encrypted` is app-level Fernet (`CREDENTIALS_FERNET_KEY`), written by `app/core/crypto.py`; provisioning refuses to store a secret without a key ([`PROVISIONING.md`](./PROVISIONING.md)).

---

## 12. V1.00 coexistence note

| V1.00 | V1.5 |
| --- | --- |
| `vouchers` admin MAC quotas | `subscriptions` customer ISP plans |
| `clients` / `devices` import matching | `subscription_devices` live sessions |
| `traffic_logs` imports | `subscription_traffic_records` provider sync |

---

## 13. Implementation deltas vs original design draft

| Item | Change |
| --- | --- |
| `provider_resources` | Added for Ruijie inventory/sync |
| `subscription_traffic_records` | Added raw traffic (keep forever) |
| `plans.is_active` | Added |
| `subscriptions.remaining_mb` | Stored + `sync_remaining()` |
| `payments.subscription_id` | Added nullable link |
| Device connect timestamps / type | Added |
| `app_settings` table | Reuse `settings` |
| Voucher status index | Removed duplicate named index (Postgres-safe) |
| `auth_sessions` | Added — revocable JWT `jti` per issued token (logout / revoke-all) |
| `password_reset_tokens` | Added — single-use customer reset tokens, SHA-256 hash only |

---

*End of database design.*
