# NetManager V1.5 — Database Design

**Status:** Design only.  
**Engine:** SQLite (V1.00) with Alembic migrations; schema must stay portable to PostgreSQL.  
**Principle:** Additive tables; do not wipe V1.00 `traffic_logs` / `vouchers` / `admin_users`.

Related: [`ARCHITECTURE.md`](./ARCHITECTURE.md).

---

## 1. Entity overview

```text
customers ──┬── payments ──┬── owner_obligations ── payout_allocations ── owner_payouts
            ├── subscriptions ──┬── subscription_credentials
            │                   ├── subscription_devices / device_sessions
            │                   └── usage_snapshots
            ├── notifications
            └── support notes (optional)

plans ── plan_ruijie_bindings

provider_outbox / audit_events / job_runs

V1.00: admin_users, vouchers, traffic_logs, clients, devices, upload_history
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
| price_amount | DECIMAL/Numeric | minor units or Decimal GHS |
| currency | | `GHS` |
| quota_mb | nullable | null ⇒ unlimited (account plans) |
| validity_hours | int | subscription wall duration from activation/payment policy |
| max_devices | int | default **2** |
| allow_custom_voucher_code | bool | UI gate; still subject to provider flag |
| is_published | bool | |
| sort_order | int | |
| created_at / updated_at | | |

**Validity policy (business):** NetManager stores `starts_at` / `ends_at` on subscription. Ruijie package `timePeriod` must be configured to cover the same (ops responsibility via binding).

### 3.2 `plan_ruijie_bindings`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| plan_id | FK plans | |
| ruijie_group_id | | Cloud network group |
| ruijie_user_group_id | | package id |
| ruijie_profile_id | | auth profile UUID |
| notes | | |
| unique(plan_id) | | one binding per plan initially |

Packages created in Ruijie Cloud UI (no create-package API). Binding is NetManager config.

---

## 4. Subscriptions & credentials

### 4.1 `subscriptions`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| customer_id | FK | |
| plan_id | FK | |
| service_type | | denormalized from plan |
| status | | see lifecycle |
| starts_at | nullable | when access became active |
| ends_at | nullable | validity end (NetManager clock) |
| quota_mb | nullable | snapshot from plan |
| used_mb | | NetManager tracked usage |
| max_devices | | snapshot (2) |
| payment_id | FK nullable | payment that funded this sub |
| provider | | `ruijie` \| `none` |
| provider_status | | `unprovisioned` \| `provisioning` \| `active` \| `revoke_pending` \| `revoked` \| `failed` |
| last_error | | sanitized |
| created_at / updated_at | | |

**Status lifecycle**

```text
draft → pending_payment → pending_provision → active
  → quota_exhausted | expired | revoked
  → (renewal creates new subscription row; prefer append-only history)
```

Renewals: **new subscription row** linked via `renewed_from_subscription_id` (nullable FK) for audit clarity.

### 4.2 `subscription_credentials`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| subscription_id | FK unique | |
| auth_kind | | `voucher` \| `account` |
| display_code | | customer-facing (memorable) |
| provider_code | | Ruijie voucher code / username |
| secret_encrypted | | voucher typically same as code; account password encrypted |
| provider_ref | | Ruijie uuid if known |
| custom_code_requested | nullable | original request |
| custom_code_status | | `accepted` \| `rejected` \| `generated_fallback` \| `n/a` |
| created_at / updated_at | | |

### 4.3 Custom voucher rules (data)

- Store requested mnemonic separately.
- If provision uses formatter → `provider_code` is Ruijie path param form.
- If fallback generate → `display_code` may equal NetManager mnemonic while `provider_code` is Ruijie `codeNo`.

---

## 5. Devices & sessions

### 5.1 `subscription_devices`

Current device roster for a subscription (max 2 concurrent **connected** enforced in app + package).

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| subscription_id | FK | |
| mac_normalized | | unique per subscription |
| mac_display | | last seen format |
| ip_address | nullable | |
| device_name | nullable | from STA `userName` / manufacturer |
| status | | `online` \| `offline` \| `disconnect_requested` |
| first_seen_at | | |
| last_seen_at | | |
| total_traffic_mb | | cumulative if known |
| provider_raw | JSON | last STA snippet (sanitized) |

Constraint: soft-enforce ≤2 `online` rows; package also set to 2.

### 5.2 `device_sessions`

Append-only session history.

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| subscription_device_id | FK | |
| started_at | | connection start |
| ended_at | nullable | disconnection time when known |
| traffic_mb | nullable | |
| end_reason | | `idle` \| `user_request` \| `enforcement` \| `unknown` \| `provider_kick` |
| source | | `ruijie_sync` \| `import` \| `manual` |

---

## 6. Usage

### 6.1 `usage_snapshots`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| subscription_id | FK | |
| captured_at | | |
| used_mb | | |
| source | | `ruijie_used_quota` \| `import_mac_sum` \| `sta_counters` |
| raw | JSON nullable | |

Subscription.used_mb updated transactionally with latest trusted source per config.

V1.00 `vouchers` / `traffic_logs` remain for admin import path (separate from customer subscriptions unless a linking table is added later).

---

## 7. Payments

### 7.1 `payments`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| customer_id | FK | |
| plan_id | FK | |
| amount | | |
| currency | | |
| method | | `paystack` \| `manual` |
| status | | `initiated` \| `pending_review` \| `confirmed` \| `rejected` \| `failed` \| `cancelled` |
| paystack_reference | unique nullable | |
| paystack_access_code | nullable | |
| manual_reference | nullable | |
| manual_proof_path | nullable | uploaded proof |
| manual_note | | customer note |
| reviewer_admin_id | nullable | |
| reviewed_at | nullable | |
| review_note | | |
| confirmed_at | nullable | |
| idempotency_key | unique | |
| created_at / updated_at | | |

Webhook events stored in `payment_webhook_events` (raw sanitized/truncated, signature ok flag, processed_at).

---

## 8. Owner accounting ledger

Do **not** use `payments.owner_paid boolean`.

### 8.1 `owner_obligations`

Each confirmed customer payment (or each subscription activation) creates one obligation for the owner share.

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| payment_id | FK | source payment |
| customer_id | FK | denormalized |
| subscription_id | FK nullable | |
| gross_amount | | customer paid |
| owner_share_amount | | amount owed to owner (policy) |
| allocated_amount | | sum of allocations ≤ owner_share |
| status | | `open` \| `partially_settled` \| `settled` \| `void` |
| opened_at | | FIFO order key |
| created_at | | |

`remaining = owner_share_amount - allocated_amount`.

### 8.2 `owner_payouts`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| amount | | cash paid to owner |
| currency | | |
| paid_at | | |
| method_note | | bank ref, etc. |
| admin_id | FK | who recorded |
| note | | |
| created_at | | |

### 8.3 `payout_allocations`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| payout_id | FK | |
| obligation_id | FK | |
| amount | | > 0 |
| created_at | | |
| unique(payout_id, obligation_id) | | optional; allow multiple lines if needed without unique |

**Allocation algorithm (FIFO):**

```text
remaining_payout = payout.amount
for obligation in open_obligations ordered by opened_at, id:
    take = min(obligation.remaining, remaining_payout)
    insert allocation(take)
    update obligation.allocated_amount += take
    update obligation.status
    remaining_payout -= take
    if remaining_payout == 0: break
if remaining_payout > 0:
    # overpayment: hold as owner_credit OR reject — prefer reject at API
```

### 8.4 Optional `ledger_entries` (double-entry mirror)

For stronger audit, each payment confirm / payout / allocation posts balanced entries:

| account | typical |
| --- | --- |
| `cash` | operator cash |
| `owner_payable` | liability |
| `revenue` | optional gross recognition |

V1.5 minimum viable accounting = obligations + payouts + allocations; ledger_entries can be Milestone later.

### 8.5 Worked example

| Event | Obligations remaining |
| --- | --- |
| Pay A 20 → obl A 20 | A20 |
| Pay B 20 → obl B 20 | A20 B20 |
| Pay C 20 → obl C 20 | A20 B20 C20 |
| Payout 40 → alloc A20,B20 | C20 |
| Pay D 20 → obl D 20 | C20 D20 |

Reports: “Next outstanding” starts at C.

---

## 9. Integration infrastructure

### 9.1 `provider_outbox`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| command | | `PROVISION` \| `REVOKE` \| `SYNC_USAGE` \| `KICK_DEVICE` \| … |
| payload | JSON | |
| status | | `pending` \| `processing` \| `succeeded` \| `failed` \| `skipped_unsupported` |
| attempts | int | |
| next_attempt_at | | |
| last_error | | |
| dedupe_key | unique | e.g. `provision:sub:123` |
| created_at / updated_at | | |

### 9.2 `audit_events`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| actor_type | | `customer` \| `admin` \| `system` \| `webhook` |
| actor_id | nullable | |
| action | | |
| entity_type / entity_id | | |
| data | JSON | sanitized |
| created_at | | |

### 9.3 `notifications`

| Column | Type | Notes |
| --- | --- | --- |
| id | PK | |
| customer_id | FK | |
| channel | | `in_app` \| `email` |
| title / body | | |
| status | | `pending` \| `sent` \| `failed` \| `read` |
| event_type | | |
| created_at | | |

### 9.4 `job_runs`

Operational history for scanners/workers.

### 9.5 `app_settings`

Key-value for non-secret feature flags (secrets stay in env). Mirror: `ruijie.client_kick`, owner share percent, etc.

---

## 10. Indexes (essential)

- `payments(paystack_reference)`, `payments(status)`, `payments(customer_id)`
- `subscriptions(customer_id, status)`, `subscriptions(ends_at)`
- `subscription_devices(subscription_id, status)`, `subscription_devices(mac_normalized)`
- `owner_obligations(status, opened_at)`
- `payout_allocations(obligation_id)`, `payout_allocations(payout_id)`
- `provider_outbox(status, next_attempt_at)`, `provider_outbox(dedupe_key)`
- `notifications(customer_id, status)`

---

## 11. Migration strategy

1. Introduce Alembic; baseline existing V1.00 tables.
2. Add V1.5 tables in ordered milestones (see BUILD_PLAN).
3. Never drop `traffic_logs` / legacy voucher columns without backup.
4. Encrypt credential columns via app-level Fernet key in env (`CREDENTIALS_FERNET_KEY`).

---

## 12. V1.00 coexistence note

| V1.00 | V1.5 |
| --- | --- |
| `vouchers` admin MAC quotas | `subscriptions` customer ISP plans |
| `clients` / `devices` import matching | `subscription_devices` live sessions |
| May later link via optional `subscriptions.legacy_voucher_id` | Not required for MVP |

Treat them as **related but separate** products surfaces initially to avoid schema tangles.

---

*End of database design.*
