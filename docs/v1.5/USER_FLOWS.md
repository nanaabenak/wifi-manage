# NetManager V1.5 — User (Customer) Flows

**Status:** Design only.  
Related: [`ARCHITECTURE.md`](./ARCHITECTURE.md), [`DATABASE_DESIGN.md`](./DATABASE_DESIGN.md).

Customers are **NetManager accounts**, not Ruijie Cloud users. Network login uses credentials NetManager provisions into Ruijie (voucher code or fixed account).

---

## 1. Register & login

```text
[Visit /c/register] → email + password (+ name/phone)
        → create customers row
        → optional verify email (later milestone)
        → JWT role=customer
        → /c/home
```

Login: email/password → JWT. Profile: update name/phone/password.

---

## 2. Browse plans & purchase

```text
[/c/plans] → list published plans (voucher quota | account unlimited)
        → select plan
        → [/c/checkout]
        → choose Paystack | Manual
```

### 2.1 Optional custom voucher code

Shown only if plan `service_type=voucher` AND plan allows custom codes AND `ruijie.custom_voucher_codes` feature enabled.

```text
Customer enters memorable code
    → validator checks NetManager uniqueness + Ruijie format policy
    → if format requires xxxx-xxxx: helper UI proposes formatted variant
    → store on payment/subscription as custom_code_requested
```

**Fallback (if provider rejects or flag false):** generate Ruijie code; show customer both “Your PIN/code” (provider) and optionally keep mnemonic as display-only label if product wants — never claim Ruijie accepts unsupported shapes.

---

## 3. Paystack checkout

```text
Create payment(initiated)
    → Paystack initialize
    → redirect/popup to Paystack
    → Paystack webhook charge.success (signature verified)
         OR client verify backup after callback
    → payment.confirmed
    → create/attach subscription(pending_provision)
    → create owner_obligation(owner_share)
    → enqueue PROVISION outbox
    → worker calls NetworkAccessProvider
    → store credentials
    → subscription.active (+ starts_at/ends_at)
    → notify customer with credentials
    → [/c/subscription] shows code/username+password, validity, quota
```

If provision fails: `provider_status=failed`; customer sees “Payment received — activation pending/retry”; admin alert.

---

## 4. Manual payment

```text
Create payment(pending_review)
    → customer enters bank/reference + optional proof upload
    → notify admin
    → wait
Admin approve
    → same pipeline from payment.confirmed onward
Admin reject
    → payment.rejected + notify customer (no provision)
```

Customer must **not** receive working credentials until confirmed.

---

## 5. View active subscription

`/c/subscription` shows:

- plan name / type
- status
- validity window
- quota used/remaining (voucher) or ∞ (account)
- credentials (copy + reveal)
- renew CTA

Multiple historical subscriptions listed under `/c/payments` / history.

---

## 6. Usage

`/c/usage`:

- time series / totals from `usage_snapshots`
- source badge (`ruijie` / `import` / `pending`)
- warning at 80% if voucher

If live sync disabled: show last known + “updated when network sync is available” — do not invent numbers.

---

## 7. Connected devices (max 2)

`/c/devices`:

| Field | Source |
| --- | --- |
| MAC / IP / name | STA sync when enabled |
| Connection time | session.started_at |
| Disconnection time | session.ended_at when known |
| Traffic | counters if available |
| Status | online / offline / disconnect_requested |

### Disconnect one device

```text
Customer taps Disconnect on device
    → audit + status=disconnect_requested
    → if ruijie.client_kick: outbox KICK_DEVICE
    → else: notify user that instant kick is unavailable;
            concurrency still enforced by package when configured;
            session ends when client goes idle/offline
```

### Free a slot for a third device

```text
Third device refused (409 device_limit, response lists the two active devices)
    → customer picks one and taps Release
    → kick attempted if ruijie.client_kick, else skipped
    → slot freed in NetManager (status=offline), response says whether the
      network session was actually terminated (it is not, today)
    → third device accepted
```

Implemented in [`ENFORCEMENT.md`](./ENFORCEMENT.md) §6.

---

## 8. Expiration & quota exhaustion (customer experience)

### Quota exhausted (voucher)

```text
Enforcer marks subscription.quota_exhausted
    → enqueue REVOKE (best-effort per flags)
    → notify: “Data finished — renew to continue”
    → credentials UI shows inactive
    → renew CTA
```

### Validity ended

```text
Scanner marks expired
    → revoke best-effort
    → notify
    → renew CTA
```

Customer cannot browse without portal auth; NetManager also refuses to show credentials as active.

Implemented in [`ENFORCEMENT.md`](./ENFORCEMENT.md): both conditions are independent, cutoff runs on the background scheduler rather than on page load, `GET /subscriptions/{id}/access` carries the exhausted state and the renewal offer, and a cut-off subscription refuses new devices. Revocation uses only documented Ruijie mechanisms — for vouchers there are none, so the voucher stays usable on the network until its package quota/period ends.

---

## 9. Renew / buy again

```text
Select plan (same or other)
    → checkout again
    → on confirm: new subscription row
    → provision new voucher/account (preferred) or recreate after revoke
    → notify new credentials
```

Do not silently extend an exhausted Ruijie voucher without a verified API path.

---

## 10. Payments & notifications history

- `/c/payments` — all payments with statuses
- `/c/notifications` — inbox (mark read)

---

## 11. Happy-path sequence (voucher + Paystack)

```text
Register → Plan (10GB/GHS20) → optional custom code → Paystack pay
  → webhook → obligation opened → Ruijie customerCreate
  → customer connects portal with code (≤2 devices)
  → usage sync / warnings → exhaust or expire → notify → renew
```

---

*End of user flows.*
