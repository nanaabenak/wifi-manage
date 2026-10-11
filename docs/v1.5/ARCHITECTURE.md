# NetManager V1.5 — Architecture

**Status:** Design only (no implementation in this document).  
**Baseline:** [`V1_00_BASELINE.md`](./V1_00_BASELINE.md)  
**Ruijie evidence:** [`RUIJIE_API_NOTES.md`](./RUIJIE_API_NOTES.md), [`RUIJIE_CAPABILITY_MATRIX.md`](./RUIJIE_CAPABILITY_MATRIX.md), [`RUIJIE_VERIFICATION.md`](./RUIJIE_VERIFICATION.md)  
**Date:** 2026-08-09

---

## 1. Guiding principles

1. **NetManager is the business system** — customers, plans, subscriptions, payments, accounting, notifications, policies.
2. **Ruijie is the network provider** — authentication, wireless access, STA telemetry. Accessed only through a **Network Access Provider** interface.
3. **V1.00 must keep working** — Uploads / Traffic Logs / Voucher Management (MAC usage from imports) remain operational admin tools.
4. **Do not claim unverified Ruijie enforcement** — capability flags gate live kick/disable/custom-code behavior; lab must unblock [`RUIJIE_VERIFICATION.md`](./RUIJIE_VERIFICATION.md) before production enforcement claims.
5. **Payments never auto-trust claims** — only Paystack webhook verification or admin approval provisions access.
6. **Auditable money** — owner payouts use ledger + allocation rows, not a boolean `paid`.

### Ruijie readiness constraint (architecture assumption)

Current lab readiness is **BLOCKED** (no AppID/credentials; disconnect API undocumented; voucher disable undocumented). Architecture therefore includes:

| Capability flag (config) | Default until lab PASS |
| --- | --- |
| `ruijie.enabled` | `false` |
| `ruijie.custom_voucher_codes` | `false` *(documented API, unverified format/charset — verification test 3)* |
| `ruijie.account_delete_revoke` | `false` |
| `ruijie.voucher_delete` | `false` *(not documented)* |
| `ruijie.client_kick` | `false` *(not documented)* |
| `ruijie.live_sta_sync` | `false` |
| `ruijie.trust_used_quota` | `false` |

When `ruijie.enabled=false`, provisioning writes **outbox intents** and fails closed for public “live network” UX unless an explicit **ops simulation mode** is on (never silence-fail to fake live access in production).

---

## 2. System context

```text
┌──────────────────┐     ┌──────────────────┐
│ Customer Web App │     │  Admin Web App   │
│ (new V1.5)       │     │ (V1.00 + extend) │
└────────┬─────────┘     └────────┬─────────┘
         │  JWT                    │  JWT (admin)
         ▼                         ▼
┌────────────────────────────────────────────┐
│              NetManager API                │
│  domains: auth, catalog, checkout,         │
│  subscriptions, devices, usage,            │
│  payments, accounting, notifications,     │
│  admin ops, V1.00 vouchers/traffic/uploads │
└───────────────┬───────────────┬────────────┘
                │               │
     ┌──────────▼──────┐   ┌────▼─────────────┐
     │ Payment adapters│   │ Network Access    │
     │ Paystack        │   │ Provider          │
     │ Manual queue    │   │ (RuijieCloud...)  │
     └──────────┬──────┘   └────┬─────────────┘
                │               │
         Paystack API     Ruijie Cloud Open API
                │               │
                │          Captive Portal / EG
```

---

## 3. Frontend architecture

Preserve **Vite + React 19 + TypeScript + Tailwind** stack.

### 3.1 Apps / route trees

Single SPA with **role-gated route trees** (simplest ops):

| Area | Who | Routes (indicative) |
| --- | --- | --- |
| **Customer** | `customer` role JWT | `/c/login`, `/c/register`, `/c/home`, `/c/plans`, `/c/checkout`, `/c/subscription`, `/c/devices`, `/c/usage`, `/c/payments`, `/c/notifications`, `/c/profile` |
| **Admin** | `admin` (existing) | Keep `/uploads`, `/traffic`, `/vouchers`; add `/admin/customers`, `/admin/plans`, `/admin/payments` (manual review), `/admin/accounting`, `/admin/subscriptions`, `/admin/ruijie`, `/admin/notifications` |

Do **not** remove V1.00 three-page product surface.

### 3.2 Frontend modules

```text
frontend/src/
  api/                 # axios clients split by domain
  context/             # Auth (extend with role), Toast, Theme
  pages/
    customer/          # new
    admin/             # new + existing Uploads/Traffic/Vouchers
  components/
    customer/
    admin/
    shared/
  features/
    checkout/
    devices/
    usage/
    accounting/        # admin tables only
```

### 3.3 Auth UX

- Separate login entry points or one login that routes by role.
- Customers: register/login/profile; password reset later milestone OK.
- Admins: existing JWT flow; enforce `must_change_password` (baseline debt fix allowed in auth milestone).
- Never store Paystack/Ruijie secrets in the browser.

### 3.4 Customer disconnect UX honesty

If `ruijie.client_kick=false`:

- UI offers “Disconnect” as **request disconnect** — NetManager marks device `disconnect_requested`, records audit, may instruct user to forget Wi‑Fi / wait for session timeout.
- Do not promise instant kick until flag flips after lab proof.

---

## 4. Backend architecture

Keep FastAPI app; add domain packages. Prefer **additive** modules over rewriting V1.00 routers.

### 4.1 Proposed package layout

```text
backend/app/
  api/v1/routers/
    auth.py                 # extend (customer + admin)
    customers.py            # new
    plans.py
    subscriptions.py
    payments.py
    accounting.py
    devices.py              # subscription devices / sessions
    notifications.py
    webhooks_paystack.py
    # existing: uploads, traffic, vouchers, clients
  domain/                   # pure business rules (no HTTP, minimal ORM)
    subscriptions/
    payments/
    accounting/
    enforcement/
  services/
    # existing import/matcher/usage
    provisioning_service.py
    enforcement_service.py
    usage_sync_service.py
    notification_service.py
    paystack_service.py
  providers/
    network/
      base.py               # Protocol / ABC
      ruijie_cloud.py
      null.py
      recording.py          # records intents when disabled
    payments/
      paystack.py
  jobs/
    worker.py               # outbox + schedules
    handlers/
  models/                   # SQLAlchemy V1.5 tables + V1.00
  schemas/
```

### 4.2 Layering rules

| Layer | May call |
| --- | --- |
| Routers | schemas, domain services, CRUD |
| Domain / services | models, providers via interfaces, outbox |
| **Providers** | external HTTP only |
| **Routers must not** | import `httpx` Ruijie URLs directly |

### 4.3 Network Access Provider (critical)

```text
NetworkAccessProvider
  authenticate_client()           # token management internal
  create_voucher(custom_code?)
  create_fixed_account(...)
  update_fixed_account(...)
  delete_fixed_account(...)       # gated
  get_voucher / list_vouchers
  get_account / list_accounts
  list_online_clients(group_id)
  get_client_history(...)
  kick_client(mac)                # raises CapabilityDisabled if flag false
  health()
```

`RuijieCloudProvider` implements mapped Open API calls from notes
(`providers/network/ruijie/`, see [`RUIJIE_PROVIDER.md`](./RUIJIE_PROVIDER.md)).  
`RecordingProvider` / feature-flag wrapper: persists `provider_outbox` rows when live call disallowed.

**Voucher code policy**

1. If `ruijie.custom_voucher_codes` and lab PASS: accept customer mnemonic → normalize to Ruijie format `xxxx-xxxx` or `xxxx-xxxx-xxxx` via formatter; call `customerCreate`.
2. Else: generate memorable NetManager display code + provision Ruijie `voucher/create` (system `codeNo`); store **both** (`display_code`, `provider_code`).
3. Never invent disable/delete voucher API.

Implemented in `services/provisioning.py` — see [`PROVISIONING.md`](./PROVISIONING.md).
Lab is still BLOCKED, so path 2 is the active one and the requested code is kept in
`custom_code_requested` with `custom_code_status=generated_fallback`.

**Revoke policy (until lab clarifies)**

| Service type | Preferred revoke (when enabled) | Fallback |
| --- | --- | --- |
| ACCOUNT | `delete_fixed_account` if `account_delete_revoke` | Outbox + admin ops; mark NetManager revoked |
| VOUCHER | Rely on package quota/period auto-expire; no delete API | Mark NetManager exhausted/expired; cannot hard-delete voucher via documented API |

### 4.4 Enforcement engine (NetManager-owned)

Triggers:

- Quota threshold reached (from NetManager usage and/or Ruijie `usedQuota` when trusted)
- `ends_at` / validity elapsed
- Admin force-revoke
- Payment void / chargeback (future)

Actions (ordered):

1. Transition subscription status in DB (source of truth for business).
2. Enqueue `provider_outbox` revoke/provision command.
3. Attempt provider operation according to flags.
4. Attempt device disconnects if `client_kick`.
5. Write `audit_events`.
6. Create `notifications`.

Worker retries with backoff; permanent failure alerts admin (does **not** silently fake success).

### 4.5 Dual usage paths (do not break V1.00)

| Path | Role in V1.5 |
| --- | --- |
| V1.00 import → `traffic_logs` → MAC voucher recalc | Admin ops + fallback / reconciliation |
| Live STA / `usedQuota` sync | Customer-facing usage when `live_sta_sync` enabled |

`usage_snapshots` / `subscription_usage` store customer-facing totals; reconciliation job can compare imported MAC sums vs provider counters.

**Implemented** in `services/usage_sync.py` — see [`TRAFFIC_SYNC.md`](./TRAFFIC_SYNC.md). Ruijie MAC → device → customer → active subscription → usage, with append-only samples in `subscription_traffic_records`, fingerprint dedupe, and per-session peak aggregation (counters are cumulative). Unresolved MACs are stored unattributed, never guessed. The V1.00 import stays the fallback via `recompute_usage_from_import()`, which reuses the V1.00 MAC-sum calculation.

### 4.6 Background jobs

Replace sole reliance on process-local `import_task_store` for **new** work (keep V1.00 import tasks initially, migrate carefully).

| Job | Schedule | Purpose |
| --- | --- | --- |
| `outbox_dispatcher` | every few seconds | Provider / Paystack side effects |
| `subscription_expiry_scanner` | `EXPIRY_SCAN_SECONDS` | Time-based expire — **implemented** (`app/jobs/handlers/enforcement.py`) |
| `quota_enforcer` | `EXPIRY_SCAN_SECONDS` + on usage update | Quota exhaustion — **implemented** |
| `ruijie_sta_sync` | configurable (`STA_SYNC_SECONDS`) | Online devices + traffic counters — **implemented** (`app/jobs/`) |
| `notification_delivery` | continuous | Email/SMS/in-app |
| `paystack_reconciliation` | hourly | Missed webhooks |

Prefer DB-backed queue (`job_runs` + `provider_outbox`) before introducing Redis; Redis optional later.

Enforcement itself lives in `services/enforcement.py` — see [`ENFORCEMENT.md`](./ENFORCEMENT.md). Quota and expiry are independent cutoff conditions; NetManager-side cutoff, audit, notification and the renewal offer always happen, while network revocation uses only documented mechanisms (account delete §2.4.2 behind flags; vouchers have none) and disconnect is reported unsupported rather than claimed. Restoration passes a gate — confirmed payment → provisioning ACTIVE → provider read-back verification → active.

Implemented as `app/jobs/` — `run_job()` records every attempt in `job_runs` (last attempt, last success, records processed/rejected, failures, duration) and `IntervalScheduler` runs daemon threads started from the app lifespan when `WORKER_ENABLED=true`, independent of any browser session. Admin control lives under `/api/v1/admin/jobs`.

---

## 5. Authentication & authorization

### 5.1 Actors

| Actor | Table | Auth |
| --- | --- | --- |
| Admin | existing `admin_users` | JWT `role=admin` |
| Customer | new `customers` | JWT `role=customer` |

Same issuer possible with `role` + `sub` claims; harden `SECRET_KEY`.

### 5.2 Authorization matrix (summary)

| Resource | Customer | Admin |
| --- | --- | --- |
| Own profile/subscription/devices/payments | R/W self | R all |
| Plans (published) | R | CRUD |
| Manual payment approve | — | W |
| Accounting ledgers | — | R/W payouts |
| V1.00 vouchers/traffic/uploads | — | full |
| Ruijie credentials config | — | server env only |

---

## 6. Payment integration

Canonical lifecycle is the channel-agnostic state machine in
[`PAYMENT_STATE.md`](./PAYMENT_STATE.md)
(`pending` → `processing` → `verified` → `provisioning` → `completed`).
`verified` means money only — never auto-ACTIVE.

### 6.1 Paystack (automated)

1. Customer selects plan → creates `payment` (`pending`) + Paystack initialize → `processing`.
2. Customer pays on Paystack.
3. Webhook `charge.success` → signature verify → `verified`.
4. Idempotent handler starts `provisioning` for the subscription draft.
5. Client also has verify endpoint as backup (never provision on unverified client claim alone).

Secrets: `PAYSTACK_SECRET_KEY`, `PAYSTACK_PUBLIC_KEY` in env.

### 6.2 Manual

1. Customer submits reference/proof → payment `pending`.
2. Admin approves/rejects with note.
3. Approve → `verified` then same provisioning pipeline as Paystack.
4. Reject → `rejected`; notify customer; no provision.

---

## 7. Accounting (owner payout) architecture

**Problem:** Customer revenue ≠ automatic owner settlement. Need FIFO allocation with history.

### Concepts

- **Customer payment (confirmed)** creates an **owner obligation** of the “network owner share” (configurable: full amount or split rule).
- **Owner payout** is cash leaving NetManager operator to the network owner.
- **Payout allocation** attaches portions of a payout to one or more obligations (partial allowed).
- Running **amount payable** = sum(obligation remaining).

Example (GHS): obligations A20, B20, C20; payout 40 → allocate A20 + B20; C20 remains; next earnings add obligation D… FIFO continues from C.

See [`DATABASE_DESIGN.md`](./DATABASE_DESIGN.md) for tables.

Business reports:

- Outstanding payable
- Settled obligations
- Payout history with allocations
- Per-customer contribution vs settled state (derived)

---

## 8. Notifications

| Channel | V1.5 scope |
| --- | --- |
| In-app inbox | Required |
| Email | Recommended (SMTP/provider) |
| SMS | Optional later |

Events: registration, payment pending/confirmed/rejected, provisioned credentials, quota warning (≥80%), quota exhausted, expired, device connect/disconnect (if known), payout irrelevant to customers.

---

## 9. Audit logging

Append-only `audit_events`:

- actor (`customer_id` / `admin_id` / `system`)
- action
- entity type/id
- before/after JSON (sanitized)
- correlation id (`payment_id`, `subscription_id`, `outbox_id`)
- timestamp

Mandatory for provision, revoke, payment confirm, payout allocate, admin override, disconnect request.

---

## 10. Error / retry handling

| Class | Strategy |
| --- | --- |
| Paystack webhook duplicate | Idempotency key = Paystack event/reference |
| Ruijie transient (timeout/`code=7`) | Exponential backoff in outbox |
| Ruijie unauthorized (`code=5`) | Dead-letter + admin alert; do not loop forever |
| Token expired (`code=4`) | Refresh then retry once |
| Capability disabled | Record intent `skipped_unsupported`; surface honest status to UI |
| Partial provision | Subscription `provision_failed`; admin retry; customer sees “processing/failed” not fake credentials |

---

## 11. Sync model

```text
Payment confirmed
    → subscription activated/pending_provision
    → outbox PROVISION
    → Ruijie create voucher/account
    → store credentials + provider refs
    → notify customer

Periodic STA sync (if enabled)
    → upsert subscription_devices / sessions
    → update usage counters
    → maybe trigger quota enforcer

Expiry scanner
    → expire subscriptions past ends_at
    → outbox REVOKE
```

V1.00 CSV path remains independent for admin MAC voucher table (legacy operator product).

---

## 12. Security considerations

- Encrypt or tightly ACL provider credentials (`ruijie_account_password`, voucher codes) at rest if SQLite file shared.
- Sanitize logs (reuse lab sanitizer patterns).
- Webhook raw body signature verification.
- Rate-limit customer register/login.
- Admin vs customer CORS same origin with role checks on every route.
- No secrets in Git (AGENT_RULES).

---

## 13. What stays from V1.00

| Keep | Why |
| --- | --- |
| Uploads / traffic import / fingerprint dedup | Admin network ops |
| MAC-normalized usage for `vouchers` table | Operator ledger / reconciliation |
| JWT admin APIs for vouchers/traffic/clients | Baseline must-not-break list |
| SQLite WAL start | Incremental migration |

| Evolve carefully | Why |
| --- | --- |
| Auth module | Add customers without breaking admin tokens |
| Background tasks | Outbox for reliability |
| Schemas | Alembic instead of only opportunistic ALTER |

---

## 14. Document map

| Doc | Contents |
| --- | --- |
| [`DATABASE_DESIGN.md`](./DATABASE_DESIGN.md) | Tables, ledger model, indexes |
| [`USER_FLOWS.md`](./USER_FLOWS.md) | Customer journeys |
| [`ADMIN_FLOWS.md`](./ADMIN_FLOWS.md) | Admin journeys including V1.00 |
| [`BUILD_PLAN.md`](./BUILD_PLAN.md) | Milestones + commit checkpoints |
| [`TEST_PLAN.md`](./TEST_PLAN.md) | Test strategy |

---

*End of architecture overview. No code in this change set.*
