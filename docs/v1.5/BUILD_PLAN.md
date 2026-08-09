# NetManager V1.5 — Build Plan

**Status:** Design only — do not implement until a milestone is explicitly assigned.  
**Baseline:** [`V1_00_BASELINE.md`](./V1_00_BASELINE.md)  
**Architecture:** [`ARCHITECTURE.md`](./ARCHITECTURE.md)  
**Ruijie gate:** Live API readiness is **BLOCKED** ([`RUIJIE_VERIFICATION.md`](./RUIJIE_VERIFICATION.md)). Milestones that touch production Ruijie calls require lab PASS first or stay behind feature flags / recording provider.

Each milestone is independently testable and ends with a **Git commit checkpoint** (message style: imperative, why-focused).

---

## Milestone map

| ID | Name | Depends on |
| --- | --- | --- |
| M0 | Branch, Alembic baseline, capability flags | — |
| M1 | Customer identity & auth | M0 |
| M2 | Plans catalog + Ruijie bindings (config only) | M0 |
| M3 | Payments core + Manual review | M1, M2 |
| M4 | Paystack automated payments | M3 |
| M5 | Subscriptions + credentials model | M3 |
| M6 | Network provider interface + outbox (no live claims) | M5 |
| M7 | Provisioning pipeline (flag-gated Ruijie) | M6, lab for live |
| M8 | Enforcement (expire/quota) + honest revoke | M5, M6 |
| M9 | Devices, usage sync, disconnect request | M5, M6 |
| M10 | Customer portal UI | M1–M5, M7–M9 (incremental OK) |
| M11 | Admin commerce/accounting UI | M3, M5, M12 |
| M12 | Owner payout ledger | M3 |
| M13 | Notifications | M5, M7, M8 |
| M14 | Ruijie lab hard-gate & production enable | M6–M9, verification PASS |
| M15 | Hardening, migration polish, docs | prior |

V1.00 Uploads/Traffic/Vouchers must stay green after every milestone.

---

## M0 — Foundation

### Objective
Create V1.5 branch hygiene, Alembic baseline for existing schema, and app settings / capability flags without changing product behavior.

### Files / modules affected
- `backend/alembic/` (new)
- `backend/app/db/` (engine hooks)
- `backend/app/models/setting.py` or new `app_settings`
- `backend/app/core/config.py` (feature flags from env)
- `docs/v1.5/` (pointer in README optional)

### Dependencies
None.

### Implementation tasks
1. Create feature branch from known V1.00 commit.
2. Wire Alembic; autogenerate/baseline current tables.
3. Add env flags: `RUIJIE_ENABLED`, `PAYSTACK_ENABLED`, capability booleans.
4. Smoke: existing `/api/health`, login, uploads still work.

### Tests
- Alembic upgrade/downgrade on empty + copy of sample DB.
- Config loads flags defaults (`ruijie.enabled=false`).

### Acceptance criteria
- Fresh DB migrates; V1.00 pages function.
- No Ruijie/Paystack network calls from app boot.

### Git commit checkpoint
`chore: add Alembic baseline and V1.5 capability flags`

---

## M1 — Customer accounts & auth

### Objective
Customers can register, log in, update profile, independently of Ruijie and of admin JWT.

### Files / modules affected
- `backend/app/models/customer.py`
- `backend/app/api/v1/routers/auth.py` (extend) or `customer_auth.py`
- `backend/app/schemas/` customer auth
- `frontend/src/pages/customer/Login.tsx`, `Register.tsx`, `Profile.tsx`
- `frontend/src/context/AuthContext.tsx` (role-aware)

### Dependencies
M0.

### Implementation tasks
1. `customers` table + password hashing (bcrypt).
2. JWT claims include `role=customer|admin`.
3. Customer register/login/me/change-password APIs.
4. Minimal customer shell routes; admin routes reject customer tokens.

### Tests
- Register → login → me.
- Customer token cannot hit `/vouchers`.
- Admin token cannot hit customer-only routes.

### Acceptance criteria
- End-to-end register/login in UI.
- V1.00 admin login unchanged.

### Git commit checkpoint
`feat: add customer registration and JWT auth`

---

## M2 — Plans & Ruijie bindings (config)

### Objective
Admin can define publishable plans and map them to Ruijie package IDs without calling Ruijie.

### Files / modules affected
- `models/plan.py`, `plan_ruijie_bindings`
- `routers/plans.py`
- `frontend` admin plans page
- seed script optional

### Dependencies
M0 (admin auth exists).

### Implementation tasks
1. CRUD plans (`voucher`|`account`, price, quota_mb, validity_hours, max_devices=2).
2. Binding fields for group/userGroup/profile IDs.
3. Public list endpoint for published plans (customer-readable).

### Tests
- Unpublished plans hidden from public list.
- Validation: account plans allow null quota; voucher requires quota_mb > 0.

### Acceptance criteria
- Admin can publish a 10GB voucher plan and an unlimited account plan with bindings stored.

### Git commit checkpoint
`feat: add ISP plans and Ruijie package bindings`

---

## M3 — Payments core + manual verification

### Objective
Manual payment submission, admin approve/reject, confirmed payment record — **no** auto provision yet (or provision stub only).

### Files / modules affected
- `models/payment.py`, webhook stub table optional
- `routers/payments.py`
- admin payments review UI
- customer checkout (manual path)

### Dependencies
M1, M2.

### Implementation tasks
1. Payment states: initiated / pending_review / confirmed / rejected / failed.
2. Customer submits manual reference (+ optional proof upload).
3. Admin approve/reject with notes + audit_events.
4. Idempotent approve.

### Tests
- Double approve does not create duplicate side effects.
- Reject never creates subscription credentials.

### Acceptance criteria
- Full manual cycle visible to customer and admin.
- Audit row on approve/reject.

### Git commit checkpoint
`feat: add manual payments with admin review`

---

## M4 — Paystack automation

### Objective
Paystack initialize + webhook signature verification → `payment.confirmed` idempotently.

### Files / modules affected
- `providers/payments/paystack.py`
- `routers/webhooks_paystack.py`
- checkout UI Paystack path
- env: `PAYSTACK_*`

### Dependencies
M3.

### Implementation tasks
1. Initialize transaction; store reference.
2. Webhook verify HMAC; persist event; confirm payment once.
3. Client verify backup endpoint (still server-side authoritative).
4. Never provision from unverified client claim alone (provision can enqueue in M5/M7).

### Tests
- Invalid signature → 401/400; no confirm.
- Replay webhook → single confirm.
- Sandbox charge success fixture.

### Acceptance criteria
- Sandbox payment confirms in DB without manual admin.
- Secrets never logged.

### Git commit checkpoint
`feat: integrate Paystack initialize and webhooks`

---

## M5 — Subscriptions & credentials store

### Objective
On payment confirm, create subscription + credential placeholders; expose status to customer/admin.

### Files / modules affected
- `models/subscription.py`, `subscription_credentials.py`
- `services/subscription_service.py`
- routers subscriptions
- link `payment_id`

### Dependencies
M3 (and M4 for auto path).

### Implementation tasks
1. Subscription lifecycle states.
2. On confirm → `pending_provision` subscription + empty/pending credentials row.
3. Custom code request fields stored.
4. Customer “active subscription” API returns safe DTO.

### Tests
- Confirm creates exactly one subscription.
- Renew creates new row with `renewed_from_subscription_id`.

### Acceptance criteria
- Customer sees pending activation after confirm before provider success.

### Git commit checkpoint
`feat: add subscriptions lifecycle and credentials records`

---

## M6 — Network provider interface + outbox

### Objective
Decouple business from Ruijie: provider protocol, recording/null implementations, outbox dispatcher skeleton.

### Files / modules affected
- `providers/network/base.py`, `null.py`, `recording.py`
- `models/provider_outbox.py`
- `jobs/outbox_dispatcher.py`
- capability flag checks

### Dependencies
M5.

### Implementation tasks
1. Define provider methods (create voucher/account, delete account, list STA, kick…).
2. Outbox commands `PROVISION` / `REVOKE` / `KICK_DEVICE`.
3. Dispatcher marks `skipped_unsupported` when flags false — **no silent success**.
4. Unit tests with fake provider.

### Tests
- Outbox processes with fake provider success.
- Kick command → `skipped_unsupported` if `client_kick=false`.

### Acceptance criteria
- App never imports Ruijie URLs outside `providers/network/`.
- Failed provider leaves subscription `failed` / outbox `failed`.

### Git commit checkpoint
`feat: add network provider interface and outbox dispatcher`

---

## M7 — Provisioning (Ruijie flag-gated)

### Objective
Wire PROVISION to RuijieCloudProvider behind `ruijie.enabled`; custom code path + fallback.

### Files / modules affected
- `providers/network/ruijie_cloud.py` (adapt from `scripts/ruijie-tests`)
- `services/provisioning_service.py`
- voucher code formatter
- customer credential reveal UI

### Dependencies
M6; **live enable** depends on lab verification PASS for auth/create.

### Implementation tasks
1. Map plan bindings → create voucher (`customerCreate` or `create`) / account `create`.
2. Formatter for `xxxx-xxxx`; fallback to generated `codeNo` + `custom_code_status`.
3. Store encrypted secrets; notify hook (M13 can no-op).
4. Feature flag off → recording provider only in prod builds.

### Tests
- Contract tests against recorded Ruijie fixtures.
- Live lab optional job in CI only with secrets.

### Acceptance criteria
- With flag off: outbox records intent, no real HTTP.
- With flag on + lab creds: test plan provisions; credentials shown.

### Git commit checkpoint
`feat: provision subscription access via Ruijie provider`

---

## M8 — Quota & expiration enforcement

### Objective
NetManager marks exhausted/expired and enqueues revoke; revoke behavior respects documented limits.

### Files / modules affected
- `services/enforcement_service.py`
- jobs: expiry scanner, quota enforcer
- account delete revoke gated; voucher hard delete not called

### Dependencies
M5, M6 (M7 for live revoke).

### Implementation tasks
1. Expiry scanner on `ends_at`.
2. Quota enforcer from `subscription.used_mb` / snapshots.
3. REVOKE outbox: account delete if flag; voucher → package reliance + status only.
4. Audit + notification events.
5. Customer UI inactive state + renew CTA.

### Tests
- Freeze clock: past `ends_at` → expired.
- used_mb ≥ quota_mb → quota_exhausted.
- Revoke with kick flag false does not claim kick success.

### Acceptance criteria
- Business state always updates even when provider revoke skipped.
- No invented voucher delete API calls.

### Git commit checkpoint
`feat: enforce subscription expiry and quota with provider revoke outbox`

---

## M9 — Devices, usage sync, disconnect request

### Objective
Track up to 2 devices; sync when enabled; customer disconnect is honest.

### Files / modules affected
- `subscription_devices`, `device_sessions`, `usage_snapshots`
- `services/usage_sync_service.py`
- customer devices/usage pages
- keep V1.00 import path intact

### Dependencies
M5, M6.

### Implementation tasks
1. STA sync job behind `live_sta_sync`.
2. Upsert devices; session start/end when observable.
3. Disconnect → `disconnect_requested` + optional KICK outbox.
4. Usage display with source badge.

### Tests
- Cannot have >2 online without policy check (app-level).
- Disconnect without kick flag → requested status, skipped kick.

### Acceptance criteria
- Customer sees devices when sync on; clear empty state when off.
- V1.00 traffic import still recalculates admin vouchers.

### Git commit checkpoint
`feat: add subscription devices and usage sync`

---

## M10 — Customer portal UI completeness

### Objective
Ship polished customer journeys: home, plans, checkout, subscription, devices, usage, payments, notifications, profile.

### Files / modules affected
- `frontend/src/pages/customer/*`
- layout for customer vs admin

### Dependencies
APIs from M1–M5, M7–M9 (can stub notifications).

### Implementation tasks
1. Implement flows in [`USER_FLOWS.md`](./USER_FLOWS.md).
2. Loading/error states; no fake live network when provision failed.
3. Responsive layout.

### Tests
- Playwright/Cypress smoke: register → manual payment pending → admin approve (shared env) → see credentials (with fake provider).

### Acceptance criteria
- All customer capabilities listed in product requirements reachable in UI.

### Git commit checkpoint
`feat: ship customer portal for plans payments and subscription`

---

## M11 — Admin commerce UI

### Objective
Admin screens for customers, plans, payments, subscriptions, Ruijie outbox (accounting may ship with M12).

### Files / modules affected
- `frontend/src/pages/admin/*`
- preserve Uploads/Traffic/Vouchers nav

### Dependencies
M2, M3, M5, M6.

### Implementation tasks
1. Pages per [`ADMIN_FLOWS.md`](./ADMIN_FLOWS.md) §§3–6,8.
2. Outbox retry buttons.
3. Do not break V1.00 nav.

### Tests
- Admin nav still includes Uploads/Traffic/Vouchers.
- Manual approve from UI triggers same service as API.

### Acceptance criteria
- Ops can run manual ISP business without SQL.

### Git commit checkpoint
`feat: add admin commerce and Ruijie outbox UI`

---

## M12 — Owner payout ledger

### Objective
Auditable obligations + payouts + FIFO allocations.

### Files / modules affected
- `owner_obligations`, `owner_payouts`, `payout_allocations`
- `domain/accounting/`
- admin accounting UI
- create obligation on payment confirm (hook from M3/M4)

### Dependencies
M3.

### Implementation tasks
1. On confirm → open obligation (`owner_share_amount` from settings %).
2. Record payout → FIFO allocate.
3. Reports: remaining payable, settled vs open, payout drill-down.
4. Reject over-allocation.

### Tests
- Example A20+B20+C20, payout 40 → C remains 20.
- Partial allocation status `partially_settled`.
- Void payment voids open obligation (policy).

### Acceptance criteria
- No boolean `owner_paid` on payments.
- Complete allocation history queryable.

### Git commit checkpoint
`feat: add owner payable ledger with FIFO payout allocation`

---

## M13 — Notifications

### Objective
In-app (+ email if configured) for payment, provision, exhaustion, expiry.

### Files / modules affected
- `notifications` table + service
- customer inbox UI
- hooks from payment/provision/enforcement

### Dependencies
M5, M7, M8.

### Implementation tasks
1. Create notification rows on domain events.
2. Mark read API.
3. Optional SMTP email worker.

### Tests
- Exhaustion creates inbox item.
- Email failure does not roll back subscription transition.

### Acceptance criteria
- Customer sees credential-ready and expiry notices.

### Git commit checkpoint
`feat: add customer notifications for payment and access events`

---

## M14 — Ruijie lab hard-gate & production enable

### Objective
Re-run `scripts/ruijie-tests`, update [`RUIJIE_VERIFICATION.md`](./RUIJIE_VERIFICATION.md), flip flags only for proven capabilities.

### Files / modules affected
- docs verification
- config defaults
- maybe `ruijie_cloud.py` fixes from lab

### Dependencies
M6–M9; real AppID + hardware for behavioral tests.

### Implementation tasks
1. Execute verification suite with secrets in local `.env` only.
2. Record PASS/FAIL/BLOCKED honestly.
3. Enable only proven flags (`custom_voucher_codes`, `account_delete_revoke`, etc.).
4. Keep `client_kick=false` unless a documented API is proven.

### Tests
- Lab checklist in capability matrix blockers 1–13.

### Acceptance criteria
- Written readiness ≠ BLOCKED for provisioning path used in prod.
- Kick remains false if still undocumented.

### Git commit checkpoint
`docs: record Ruijie lab verification and enable proven provider flags`

---

## M15 — Hardening & release polish

### Objective
Security, performance, docs, CI tests green; prepare release notes.

### Files / modules affected
- CI config, rate limits, SECRET_KEY guidance
- README / PROJECT.md updates
- encrypt credentials at rest if not done

### Dependencies
Prior milestones intended for release.

### Implementation tasks
1. Enforce admin `must_change_password`.
2. Credential encryption key required in prod.
3. Load tests light touch on outbox.
4. Update AGENT_RULES links to final docs.

### Tests
- Full TEST_PLAN smoke.

### Acceptance criteria
- V1.00 + V1.5 smoke pass; no secrets in git.

### Git commit checkpoint
`chore: harden V1.5 release and update documentation`

---

## Parallelism notes

- M12 (ledger) can start right after M3.
- M10 UI can track APIs milestone-by-milestone.
- M7 live Ruijie must not block M1–M6, M12 development.

## Explicit non-goals per early milestones

- Rewriting V1.00 usage formula.
- Implementing undocumented Ruijie kick/voucher-delete.
- Replacing CSV import with live sync as sole source.

---

*End of build plan.*
