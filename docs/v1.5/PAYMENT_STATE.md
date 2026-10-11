# Payment State Machine — NetManager V1.5

**Code:** `backend/app/services/payment_state.py`  
**Model:** `backend/app/models/payment.py`  
**Tests:** `backend/tests/test_payment_state.py`  
**Migration:** `c8e4a91b3d70_payment_state_machine.py`

Channel adapters (manual review, Paystack) live in `services/payments.py` and
**call into** this module. Do not put gateway or form logic here.

---

## States

```text
PENDING → PROCESSING → VERIFIED → PROVISIONING → COMPLETED

Failure terminals:
  REJECTED | FAILED | PROVISIONING_FAILED
```

| Status | Meaning |
| --- | --- |
| `pending` | Payment row created; money not yet accepted |
| `processing` | In flight at a gateway / under review |
| `verified` | Money accepted. **Does not** activate network access |
| `provisioning` | Ruijie provisioning has been started for this payment |
| `completed` | Provisioning succeeded (subscription ACTIVE is still owned by provisioning) |
| `rejected` | Explicit rejection (admin or gateway) |
| `failed` | Processing failed before money was accepted |
| `provisioning_failed` | Money still good; access was not granted — retryable |

---

## Hard rules

1. **Payment status ≠ subscription status.** `verify_payment()` never sets a
   subscription to `active`. Use `ensure_subscription_draft()` to attach a
   `pending_provision` subscription after VERIFIED; activation is
   `provision_subscription()`'s job.
2. **Unique `transaction_reference`.** Creating again with the same reference
   (or the same `idempotency_key`) returns the existing row.
3. **Audit trail.** Every create/transition writes `payment.created` or
   `payment.transition` to `audit_events` with `from_status`, `to_status`,
   `status_changed_at`, `transaction_reference`, and actor when known.

---

## Service surface (for other agents)

```python
from app.services import payment_state
from app.services.payment_state import PaymentStatus

payment_state.create_payment(...)          # → PENDING (idempotent)
payment_state.mark_processing(payment)
payment_state.verify_payment(payment)      # money only
payment_state.ensure_subscription_draft(payment)  # pending_provision, never ACTIVE
payment_state.start_provisioning(payment)
payment_state.complete_payment(payment)
payment_state.reject_payment(payment)
payment_state.fail_payment(payment)
payment_state.fail_provisioning(payment)   # retry via start_provisioning
payment_state.money_is_verified(payment)
payment_state.list_transitions(db, payment.id)
```

Illegal transitions raise `ServiceError(code="invalid_state", status_code=409)`.

---

## Allowed transitions

| From | To |
| --- | --- |
| pending | processing, verified, rejected, failed |
| processing | verified, rejected, failed |
| verified | provisioning |
| provisioning | completed, provisioning_failed |
| provisioning_failed | provisioning |
| completed / rejected / failed | *(terminal)* |

---

## Manual channel (off-Paystack)

**Orchestration:** `backend/app/services/payments.py` (`create_manual_payment`,
`confirm_payment`, `reject_payment`)  
**Tests:** `backend/tests/test_manual_payments.py`  
**Admin UI:** `/payments` (functional list + detail)

### Flow

```text
GET  /payments/manual/instructions   ← account / MoMo details from config
Customer POST /payments/manual       → PENDING (no access, no provision)
Admin GET /admin/payments?method=manual&status=pending
Admin POST .../approve               → VERIFIED → provision → COMPLETED|PROVISIONING_FAILED
Admin POST .../reject                → REJECTED (reason required; no provision)
```

Approve is idempotent: a second approve returns the same subscription and does
not create a second provisioned credential. Every approve/reject stores
`reviewer_admin_id`, `reviewed_at`, and `review_note`.

### Config (env)

`MANUAL_PAYMENT_ACCOUNT_NAME`, `MANUAL_PAYMENT_ACCOUNT_NUMBER`,
`MANUAL_PAYMENT_BANK_NAME`, `MANUAL_PAYMENT_MOMO_NUMBER`,
`MANUAL_PAYMENT_MOMO_NAME`, `MANUAL_PAYMENT_INSTRUCTIONS`,
`MANUAL_PAYMENT_TITLE`.

---

## Paystack channel (Agent 14)

**Provider:** `backend/app/providers/payments/paystack.py`  
**Orchestration:** `backend/app/services/payments.py`  
**Tests:** `backend/tests/test_paystack.py`

### Flow

```text
Customer POST /payments/paystack/initialize
  → PENDING → PROCESSING + Paystack POST /transaction/initialize
  → browser pays on Paystack

Paystack POST /webhooks/paystack  (or customer POST /payments/paystack/verify)
  → HMAC-SHA512 signature check (x-paystack-signature vs secret key)
  → idempotent PaymentWebhookEvent (event_id = charge.success:{id})
  → GET /transaction/verify/:reference (server-side truth)
  → amount / currency / reference / status vs selected plan
  → confirm_payment → VERIFIED → provision → COMPLETED | PROVISIONING_FAILED
```

Frontend “payment succeeded” is never enough. `/payments/paystack/verify` still
calls Paystack verify; webhook path does the same.

### Endpoints

| Method | Path | Role |
| --- | --- | --- |
| POST | `/api/v1/payments/paystack/initialize` | Customer — start charge |
| POST | `/api/v1/payments/paystack/verify` | Customer — backup after redirect |
| POST | `/api/v1/webhooks/paystack` | Paystack — signed webhook |
| POST | `/api/v1/admin/payments/{id}/retry-provision` | Admin — retry Ruijie only |

### Secrets

- `PAYSTACK_SECRET_KEY` — backend/worker only (initialize, verify, webhook HMAC).
- `PAYSTACK_PUBLIC_KEY` / `VITE_PAYSTACK_PUBLIC_KEY` — public only.
- Never commit secret keys; never put them in frontend code.

### Dashboard (manual)

1. Enable `PAYSTACK_ENABLED=true` and set `PAYSTACK_SECRET_KEY` on the API host.
2. Paystack Dashboard → Settings → API Keys & Webhooks → Webhook URL:
   `https://<PUBLIC_API_HOST>/api/v1/webhooks/paystack`
3. Optional callback URL uses `PUBLIC_API_BASE_URL` → `/c/payments/return`
   (or pass `callback_url` when initializing).
4. Use **test** keys on staging; **live** keys only in production.
