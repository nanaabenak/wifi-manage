# NetManager V1.5 — Admin Flows

**Status:** Design only.  
Related: [`ARCHITECTURE.md`](./ARCHITECTURE.md), [`V1_00_BASELINE.md`](./V1_00_BASELINE.md).

Admins continue to use the V1.00 operator tools and gain commerce/accounting/Ruijie ops screens.

---

## 1. Login (existing + hardening)

```text
[/login] → JWT admin
    → enforce must_change_password before other admin pages (recommended fix)
```

---

## 2. V1.00 flows (must preserve)

| Flow | Page | Behavior |
| --- | --- | --- |
| Upload clients/traffic | `/uploads` | Background import, history, post-traffic voucher recalc |
| Browse traffic | `/traffic` | Search, unmatched, MAC totals |
| Manage MAC vouchers | `/vouchers` | CRUD, stats, export, recalculate |

These remain independent of customer subscriptions unless explicitly linked later.

---

## 3. Plan catalog setup

```text
[/admin/plans]
  → create plan (voucher|account, price, quota_mb, validity_hours, max_devices=2)
  → bind Ruijie package IDs (group, userGroup, profile)
  → publish
```

**Ops prerequisite:** create matching User Group packages in Ruijie Cloud UI (quota/period/concurrent=2). Document in admin Ruijie help panel.

---

## 4. Manual payment review

```text
[/admin/payments?status=pending_review]
  → open payment + proof
  → Approve → confirm payment → obligation → provision outbox
  → Reject → note + notify customer
```

Idempotent: approving twice must not double-provision (dedupe outbox key).

---

## 5. Subscription oversight

```text
[/admin/subscriptions]
  → filter by status / customer
  → view credentials (audit access)
  → Retry provision / Retry revoke
  → Force expire (business) + enqueue revoke
```

Never show Ruijie AppSecret in UI.

---

## 6. Customers

```text
[/admin/customers]
  → search, disable login, view payments/subs/devices
```

---

## 7. Accounting / owner payouts

```text
[/admin/accounting]
  → dashboard: total owner payable remaining
  → obligation list (open / partial / settled) FIFO order
  → record payout (amount, date, bank note)
       → system allocates FIFO
       → show allocations A,B settled; C remaining…
  → payout history drill-down
  → export CSV
```

Cannot mark obligation settled without allocation rows.

---

## 8. Ruijie ops / capability flags

```text
[/admin/ruijie]
  → health: token ok? (no secrets displayed)
  → flags: kick/custom codes/live sync (read-only if env-locked)
  → outbox: pending/failed commands, retry
  → last STA sync errors
```

Lab scripts remain in `scripts/ruijie-tests/` for deep verification.

---

## 9. Notifications broadcast (optional)

Admin can resend credential email / push in-app notice for a subscription.

---

## 10. Incident flows

| Incident | Admin action |
| --- | --- |
| Paystack paid but not provisioned | Inspect webhook log → retry outbox PROVISION |
| Ruijie unauthorized | Fix AppID grant; leave subs in failed; do not fake active |
| Customer says no internet but sub active | Check devices/STA; package concurrent; portal config (ops) |
| Over-payout attempt | API rejects leftover amount without open obligations |

---

## 11. Enforcement visibility

Admin sees timeline on subscription:

- payment confirmed
- provision result
- usage milestones
- expire/exhaust
- revoke attempts (succeeded / skipped_unsupported / failed)

Honest labels when kick unsupported.

---

*End of admin flows.*
