# Quota and Subscription Access Enforcement — NetManager V1.5

**Implements:** Agent 12.
**Code:** `backend/app/services/enforcement.py`, `backend/app/jobs/handlers/enforcement.py`, `backend/app/services/devices.py`.
**Tests:** `backend/tests/test_enforcement.py` (+ endpoint coverage in `tests/test_v15_api.py`).
**Reads:** [`RUIJIE_CAPABILITY_MATRIX.md`](./RUIJIE_CAPABILITY_MATRIX.md), [`RUIJIE_VERIFICATION.md`](./RUIJIE_VERIFICATION.md), [`USER_FLOWS.md`](./USER_FLOWS.md) §7–§9.

---

## 1. What Ruijie can actually enforce

This is the part that decides everything else, so it comes first. Enforcement is
split into what NetManager controls and what the network controls, because only
one of the two is proven.

| Step | Mechanism | Status |
| --- | --- | --- |
| Mark the subscription cut off, audit it, notify, stop showing credentials as usable, offer renewal | NetManager database | **Works.** Always happens, regardless of Ruijie. |
| Refuse to register a new device on a cut-off subscription | NetManager database | **Works.** |
| Revoke a **voucher** | *none* | **No API exists.** Manual V2.0.3 has no voucher disable/update/delete endpoint (matrix row "Disable / delete voucher", blocker 7). |
| Revoke a **fixed account** | `DELETE /service/api/open/auth/account/delete/{groupId}` §2.4.2 | **Documented, unverified.** Whether deletion drops live sessions is blocker 6. Gated by `RUIJIE_ACCOUNT_DELETE_REVOKE` **and** `RUIJIE_ALLOW_MUTATIONS`, both default false. |
| Disconnect a live client | *none* | **No API exists.** "Client Disconnect" is a Cloud UI feature, not REST (blocker 8). Gated by `RUIJIE_CLIENT_KICK`, default false. |
| Block at quota / period automatically | Ruijie package `quota` + `timePeriod` | **Documented, unverified.** The package is the real network-side enforcement; whether it cuts sessions and how fast is blockers 4–5. |
| Limit concurrent devices | Ruijie package `noOfDevice` = 2 | **Documented, unverified** (blocker: matrix row "Two concurrent-device enforcement"). |

The consequence, stated plainly because it changes what the product can promise:
**for voucher plans NetManager cannot cut off the network.** It cuts off the
subscription, and the voucher stays usable until the Ruijie package's own quota
or period ends. `EnforcementResult.revoke.mechanism` says `not_documented` in
that case and the reason string is carried into the audit event, the admin API,
and `subscription.last_error` — never rounded up to "revoked".

Nothing here invents an endpoint, and no capability is enabled by default.

---

## 2. Cutoff conditions

Two conditions, evaluated independently; either is sufficient.

```text
used_mb >= quota_mb   → quota_exhausted     (quota plans only; quota_mb NULL = unlimited)
now     >= ends_at    → expired
```

`evaluate()` returns the list of conditions that hold. When both hold, both are
recorded, and the stored status is `expired`: time cannot be topped up, data
can, so expiry is the stronger statement. A subscription already
`quota_exhausted` therefore escalates to `expired` when its window ends.

### What a cutoff does

1. `subscriptions.status` → `quota_exhausted` or `expired`.
2. Revocation through the documented mechanism for the plan type (§1).
3. Client disconnect, only if `RUIJIE_CLIENT_KICK` is on; otherwise reported unsupported.
4. `audit_events` row `subscription.enforced` carrying reasons, usage, quota, `ends_at`, and the full revoke/disconnect outcome.
5. `notifications` row — "Data finished" / "Subscription expired", both with a renew call to action.
6. `GET /api/v1/subscriptions/{id}/access` shows the exhausted state, and `can_renew` + `renew_plan_id` carry the renewal offer.

Steps 1, 4, 5, 6 never depend on Ruijie succeeding. Step 2 failing is recorded,
not hidden: the customer stays cut off in NetManager, `provider_status` stays
`revoke_pending`, an `enforcement.revoke_failed` audit event is written, and an
admin can retry with `POST /admin/subscriptions/{id}/retry-revoke`.

---

## 3. Idempotency

Repeated enforcement is a no-op, which matters because two jobs plus the usage
path plus an admin button can all reach the same subscription.

| Guard | Effect |
| --- | --- |
| `status == target` → return `changed=False` before any write | No duplicate audit event, no duplicate notification |
| `provider_status in (revoked, revoke_pending)` → skip the provider call | The Ruijie delete happens at most once |
| `provider_outbox.dedupe_key` | A queued REVOKE/KICK intent is stored once even across restarts |
| `used_mb`/`remaining_mb` recomputed from the same inputs | State cannot drift between runs |

`force_revoke=True` (admin retry only) is the single way past the second guard.

---

## 4. Background execution

Enforcement runs in `app/jobs/`, on the interval scheduler started from the app
lifespan when `WORKER_ENABLED=true` — never in a request handler, so cutoff does
not wait for a customer to open the PWA.

| Job | Interval | Scope |
| --- | --- | --- |
| `subscription_expiry_scanner` | `EXPIRY_SCAN_SECONDS` (default 60) | expiry only |
| `quota_enforcer` | `EXPIRY_SCAN_SECONDS` | quota only |
| `subscription_alerts` | `EXPIRY_SCAN_SECONDS` | soft alerts only (no status change) |

Both enforcement jobs walk subscriptions in `active` or `quota_exhausted` and
delegate to the same `enforce_subscription()`, so a subscription cannot be cut
off two different ways. Soft alerts (`quota_warning` / `quota_critical` /
`quota_danger` / `expiry_approaching`) are separate — see
[`JOBS.md`](./JOBS.md).
Every run is recorded in `job_runs` with counts of what was enforced, revoked,
left unrevoked, or failed. Quota is additionally enforced the moment usage is
recorded (`services/usage.py` → `mark_quota_exhausted`), so the periodic scan is
a safety net rather than the only path.

Admin visibility: `GET /api/v1/admin/jobs`, `/admin/jobs/runs`, and
`POST /admin/jobs/{name}/run`.

---

## 5. Restoration

Access is restored only at the end of this chain, and every link is checked:

```text
payment.status == confirmed
    → subscription created / renewed  (renewed_from_subscription_id set)
    → provisioning reports success    (provisioning_state == ACTIVE)
    → provider read-back verification
    → status = active
    → credentials released to the customer
```

`restore_access()` refuses at the first link that does not hold, and the reason
is returned rather than swallowed:

| Verification | Meaning | Result |
| --- | --- | --- |
| `payment_unconfirmed` | No confirmed payment | Refused |
| `not_provisioned` | Provisioning never reached ACTIVE | Refused |
| `failed` | Provider says the credential is absent or expired | Refused **and demoted** to `pending_provision` / `FAILED`, with `restore.verification_failed` audited |
| `unsupported` | This provider cannot read credentials back (recording provider), or the read-back itself failed on transport | Allowed, recorded as unverified |

The `unsupported` case is deliberate: "we could not check" is not evidence of
absence, and treating a Ruijie timeout as proof the voucher is gone would
destroy a paying customer's access. The distinction lives in the provider
contract — `ok=False, skipped=False` means absent, `ok=False, skipped=True`
means unverifiable.

Verification uses the documented list APIs (§2.3.3 vouchers, §2.4.3 accounts),
which are reads. It exists because `customerCreate` returns only
`{code:0,msg:"OK."}` and never echoes the voucher (API notes UNKNOWN #20), so
"the create call succeeded" and "the credential exists" are not the same claim.

A payment record alone never restores access. `confirm_payment()` runs this gate
whenever the customer had a previously enforced subscription.

---

## 6. Two-device rule

The Ruijie package's `noOfDevice = 2` is the network-side limit (documented,
unverified). NetManager enforces the same limit in its own bookkeeping so the
customer gets a usable answer instead of a silent portal failure.

A third device is refused with `409 device_limit`, and the refusal carries the
occupied slots so the UI can offer a choice:

```json
{"detail": {"code": "device_limit",
            "data": {"max_devices": 2,
                     "active_devices": [{"id": 7, "mac_display": "AA:BB:...:01",
                                         "device_name": null, "ip_address": "10.0.0.5",
                                         "status": "online", "last_seen_at": "..."}]}}}
```

The customer frees a slot with
`POST /api/v1/devices/subscription/{id}/{device_id}/release`, after which the
third device is accepted. The response is explicit about what actually happened:

- `slot_released: true` — NetManager freed the slot.
- `network_disconnected: false` — no Ruijie disconnect API exists, so the released device may stay connected until it drops on its own. When `RUIJIE_CLIENT_KICK` is enabled a kick is attempted first and this flips to `true`.

Release is separate from the existing `.../disconnect` action, which records a
disconnect *request* and keeps the slot held. Cut-off subscriptions refuse new
devices entirely (`409 subscription_inactive`, with `can_renew`).

Synchronization bypasses both rules (`enforce_limit=False`,
`enforce_status=False`): Ruijie reports what is actually online, and refusing to
record a third device would hide reality rather than enforce anything.

---

## 7. API surface

| Endpoint | Who | Purpose |
| --- | --- | --- |
| `GET /api/v1/subscriptions/{id}/access` | customer (owner) | Usable? why not? renewal offer, slots, what the network can enforce |
| `POST /api/v1/devices/subscription/{id}/{device_id}/release` | customer (owner) | Free a concurrent-device slot |
| `POST /api/v1/admin/subscriptions/{id}/enforce` | admin | Evaluate and apply cutoff now |
| `POST /api/v1/admin/subscriptions/{id}/retry-revoke` | admin | Retry a failed or deferred network revocation |
| `POST /api/v1/admin/subscriptions/{id}/restore` | admin | Run the restoration gate |
| `POST /api/v1/admin/subscriptions/{id}/force-expire` | admin | Manual cutoff (same enforcement path) |

---

## 8. Configuration

| Setting | Default | Effect |
| --- | --- | --- |
| `WORKER_ENABLED` | `false` | Starts the scheduler that runs enforcement |
| `EXPIRY_SCAN_SECONDS` | `60` | Interval for both enforcement jobs, re-read each tick |
| `RUIJIE_ENABLED` | `false` | Live provider vs recording provider |
| `RUIJIE_ALLOW_MUTATIONS` | `false` | Required for any write, including revoke |
| `RUIJIE_ACCOUNT_DELETE_REVOKE` | `false` | Allows account delete as the revoke mechanism (blocker 6) |
| `RUIJIE_CLIENT_KICK` | `false` | Allows disconnect attempts (blocker 8 — leave off until an actual channel exists) |

---

## 9. Blockers

Unchanged by this work; the code is exercised against mocks only.

- **Blocker 4 / 5** — whether Ruijie auto-blocks at package quota / period, and how fast. Until proven, NetManager cutoff is a business-state cutoff, not a guaranteed network cutoff.
- **Blocker 6** — whether account delete drops live sessions. `RUIJIE_ACCOUNT_DELETE_REVOKE` stays off until it does.
- **Blocker 7** — no voucher revoke API. The product needs a decision here: either accept that an exhausted voucher stays usable until the package ends, or shorten packages so the gap is small.
- **Blocker 8** — no disconnect API. Enforcement never claims sessions were terminated.
- **Two-device**: the package `noOfDevice` behavior on a third device (refuse vs displace) is unverified, so NetManager's own refusal is the only limit that is certain to apply.
