# NetManager V1.5 — Subscription Provisioning

**Status:** Implemented (Agent 10).
**Scope:** turning a confirmed payment into working network access through the
Ruijie provider ([`RUIJIE_PROVIDER.md`](./RUIJIE_PROVIDER.md)).
Related: [`USER_FLOWS.md`](./USER_FLOWS.md), [`RUIJIE_CAPABILITY_MATRIX.md`](./RUIJIE_CAPABILITY_MATRIX.md).

NetManager owns the state machine; the provider owns the vendor call. All
provisioning logic lives in `backend/app/services/provisioning.py` and reaches
Ruijie only through `NetworkAccessProvider`.

---

## 1. States

| State | `subscriptions.provider_status` | Meaning |
| --- | --- | --- |
| `PENDING` | `unprovisioned` | Payment confirmed, nothing attempted (or Ruijie disabled and the intent is queued). |
| `PROVISIONING` | `provisioning` | An attempt is in flight; a second attempt is refused with `409 provision_in_progress`. |
| `ACTIVE` | `active` | The provider confirmed the resource exists. Only now does `subscriptions.status` become `active`. |
| `FAILED` | `failed` | The attempt failed. Payment and subscription are preserved; retry is allowed. |

The canonical name is exposed as `provisioning_state` on every subscription
response. The column keeps its historical values (`revoke_pending` / `revoked`
pass through unchanged) so no migration was needed.

**Activation rule.** `subscriptions.status` never becomes `active` before the
provider confirms. `POST /admin/subscriptions/{id}/activate` now returns
`409 not_provisioned` unless provisioning state is `ACTIVE` — the previous
"ops helper that does not imply live Ruijie success" would have sold access that
does not exist.

```text
payment.confirmed
  → subscription(pending_provision) + credential placeholder + provider_resource(pending)
  → PROVISIONING (claim)
  → provider call
       ok   → store identifier + credential → ACTIVE → subscription.active (+ starts_at/ends_at)
       fail → FAILED (last_error, audit, notification) → retry allowed
```

## 2. Voucher plans

1. Plan must carry a `plan_ruijie_bindings` row (`ruijie_group_id`,
   `ruijie_user_group_id`, `ruijie_profile_id`). Without it provisioning fails
   with `plan_binding_missing` and **no provider call is made** — packages are
   created in the Cloud UI, and guessing IDs would provision the wrong product.
2. `create_voucher` → Ruijie `voucher/create` (§2.3.1) or `voucher/customerCreate`
   (§2.3.2) when custom codes are verified.
3. On success NetManager stores:
   - `subscription_credentials.provider_code` / `display_code` = the Ruijie `codeNo`
   - `subscription_credentials.provider_ref` and `provider_resources.provider_ref` = Ruijie `uuid`
   - `provider_resources.provision_status = active`, `sync_status = ok`, `last_synced_at`

## 3. Custom voucher codes

Gated by `RUIJIE_CUSTOM_VOUCHER_CODES`, which **defaults to false** because
blocker 2 in [`RUIJIE_VERIFICATION.md`](./RUIJIE_VERIFICATION.md) is unproven:
the manual documents the `xxxx-xxxx` format but not the charset, uniqueness
behaviour, or whether `tenantId` is required.

| Situation | Behaviour | `custom_code_status` |
| --- | --- | --- |
| No code requested | Ruijie-generated code | `n/a` |
| Requested, capability unverified | **Documented fallback**: Ruijie-generated code | `generated_fallback` |
| Requested, plan disallows custom codes | Ruijie-generated code | `generated_fallback` |
| Requested, capability verified | `customerCreate` with the code formatted to `xxxx-xxxx` | `accepted` |
| Requested, Ruijie rejects the code | Falls back to a generated code in the same attempt | `rejected` |

The requested code is always retained in `custom_code_requested`, so nothing
pretends the customer's choice was honoured. A code is only shown to the
customer after Ruijie confirms it.

## 4. Unlimited (account) plans

`create_fixed_account` (§2.4.1) with username `nm{customer_id}s{subscription_id}`
(alphanumeric, well under the 32-character UI limit) and a 16-character
generated password.

The password is generated and **stored encrypted before** the call, so a retry
re-sends the same secret and the stored value always matches what Ruijie
received. Quota stays `NULL` (unlimited); the package supplies the period and
concurrency limits.

## 5. Credential storage and exposure

- Secrets are encrypted at rest with Fernet using `CREDENTIALS_FERNET_KEY`
  (`app/core/crypto.py`). There is no plaintext fallback: if the key is missing,
  account provisioning fails with `encryption_not_configured` rather than
  writing a password in the clear. Generate one with
  `python -c "from app.core.crypto import generate_key; print(generate_key())"`.
- `GET /api/v1/subscriptions/{id}/credential` returns the working credential to
  the owning customer only (`403` for anyone else, `409 not_provisioned` before
  provisioning succeeds), and records a `credential.revealed` audit event.
  `is_usable` reflects whether the subscription is currently active.
- Passwords never appear in `SubscriptionOut`, notifications, or logs.

## 6. Failure handling

On any provider failure — business error, transport error, timeout, ambiguous
write that could not be reconciled, or missing plan binding:

- the payment stays `confirmed` and keeps its subscription link;
- the subscription row survives with `status = pending_provision`;
- `subscriptions.last_error` and `provider_resources.last_error` record the reason;
- a `provision.failed` audit event and a "Payment received — activation pending"
  notification are written;
- retry is available via `POST /admin/subscriptions/{id}/retry-provision`.

**Duplicate prevention** has three layers: an `ACTIVE` subscription returns
early without calling the provider; an in-flight attempt is refused (row locked
with `SELECT … FOR UPDATE` on PostgreSQL); and the provider itself reads before
writing and reconciles ambiguous writes.

## 7. Ruijie disabled

With `RUIJIE_ENABLED=false` (the default) provisioning records a `PROVISION`
intent in `provider_outbox` and stays `PENDING`. No credential is exposed and no
subscription is activated — the honest state while the lab is blocked.

## 8. Configuration

| Variable | Default | Effect |
| --- | --- | --- |
| `RUIJIE_ENABLED` | `false` | `true` switches from outbox recording to live provisioning |
| `RUIJIE_ALLOW_MUTATIONS` | `false` | Must be `true` for any create call to leave the client |
| `RUIJIE_CUSTOM_VOUCHER_CODES` | `false` | Enable only after verification test 3 passes |
| `CREDENTIALS_FERNET_KEY` | empty | Required before account credentials can be stored |

## 9. Tests

`backend/tests/test_provisioning.py` (21 tests, provider faked at the
`NetworkAccessProvider` seam plus one end-to-end case over a mocked Ruijie HTTP
transport):

- voucher creation stores code, uuid, and activates the subscription
- account creation stores an encrypted password and reveals it to the owner
- credentials withheld (409) before provisioning and from non-owners (403)
- provider failure preserves payment and subscription, records the error
- timeout marks FAILED and a later retry succeeds
- retry re-sends the same account password
- duplicate provisioning calls the provider once; in-flight attempts are refused
- double payment confirmation provisions once
- unverified custom code falls back to a generated code; verified code is sent
  formatted; a rejected code falls back within the same attempt
- missing plan binding fails without touching the provider
- missing encryption key fails instead of storing a plaintext secret
- Ruijie disabled records an outbox intent and stays PENDING
- audit trail contains `provision.failed` and `provision.succeeded`

## 10. Not done here

- No background worker: provisioning runs inline on payment confirmation, and
  retries are operator-triggered.
- Revocation, renewal, and usage sync remain out of scope.
- Everything still depends on the capability matrix blockers; nothing in this
  layer has been exercised against a live Ruijie tenant.
