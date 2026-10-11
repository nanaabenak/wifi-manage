# NetManager V1.5 — Test Plan

**Status:** Design only.  
Related: [`BUILD_PLAN.md`](./BUILD_PLAN.md), [`ARCHITECTURE.md`](./ARCHITECTURE.md), [`RUIJIE_VERIFICATION.md`](./RUIJIE_VERIFICATION.md).

Every feature milestone must add automated tests. Live Ruijie tests stay in `scripts/ruijie-tests/` and are **not** silently skipped-as-pass in CI without credentials.

---

## 1. Test layers

| Layer | Tooling (recommended) | Purpose |
| --- | --- | --- |
| Unit | `pytest` | Domain: accounting FIFO, voucher code formatter, subscription state machine, enforcement |
| API | `pytest` + FastAPI `TestClient` | Routers, authz, webhooks, idempotency |
| Provider contract | `pytest` + fixtures/VCR | Ruijie/Paystack adapters with recorded responses |
| Job/outbox | `pytest` | Dispatcher retries, `skipped_unsupported` |
| Frontend unit | Vitest + Testing Library | Formatters, auth gate, device disconnect honesty |
| E2E smoke | Playwright | Customer + admin critical paths against test DB |
| Lab | `scripts/ruijie-tests` | Real Cloud API / hardware — manual/scheduled |

Preserve existing: `backend/tests/test_usage_calculation_service.py` (MAC normalize). Expand; do not delete.

---

## 2. Non-negotiable regression (V1.00)

Must remain green after each milestone:

| ID | Case |
| --- | --- |
| R1 | Admin login JWT |
| R2 | Upload traffic → fingerprint dedup → `recalculate_all_vouchers` |
| R3 | Voucher usage `used_gb = mb/1024`, status 80/100 bands |
| R4 | Traffic search / unmatched / MAC analytics normalize |
| R5 | Voucher CRUD validations (quota>0, ≥1 MAC, unique code) |
| R6 | `GET /api/health` |
| R7 | Customer JWT cannot access admin voucher/traffic routers |

---

## 3. Domain unit tests

### 3.1 Accounting (M12)

| Case | Expect |
| --- | --- |
| A20,B20,C20 + payout 40 | A,B settled; C remaining 20 |
| Payout 10 against A20 | A partial 10; status `partially_settled` |
| Payout larger than open sum | Reject or leave credit policy — assert chosen behavior |
| Second payout 20 | Settles C |
| Void obligation | Not allocatable; does not break FIFO of others |
| Allocations immutable | No silent rewrite of history |

### 3.2 Subscription state machine (M5/M8)

| Case | Expect |
| --- | --- |
| confirm payment | → `pending_provision` |
| provision success | → `active` with starts/ends |
| used≥quota | → `quota_exhausted` |
| now>ends_at | → `expired` |
| renew | new row; old remains terminal |

### 3.3 Voucher code policy (M7)

| Case | Expect |
| --- | --- |
| Valid mnemonic → format | `xxxx-xxxx` path |
| Custom disabled | fallback generate; status `generated_fallback` |
| Duplicate display_code | rejected at NetManager layer |

### 3.4 Enforcement honesty (M8/M9)

| Case | Expect |
| --- | --- |
| revoke + kick flag false | outbox kick `skipped_unsupported`; sub still expired |
| voucher revoke | no call to non-existent voucher delete |

---

## 4. API tests

### Auth (M1)
- Register validation; duplicate email; login; role isolation.

### Plans (M2)
- Public list filter `is_published`.
- Admin CRUD authz.

### Payments (M3/M4)
- Manual pending_review → approve → confirmed once.
- Paystack webhook bad signature.
- Paystack replay idempotency.
- Client “I paid” without webhook does **not** confirm alone (verify endpoint must hit Paystack).

### Subscriptions (M5/M7)
- Customer reads only own subscription.
- Credentials hidden until provision success (or show pending state).

### Accounting (M12)
- Create payout allocates FIFO.
- List outstanding payable.

### Devices (M9)
- Disconnect sets `disconnect_requested`.
- Max two online enforced in service tests.

### Webhooks
- Raw body preserved for signature; secrets not in response.

---

## 5. Provider / outbox tests

| Case | Expect |
| --- | --- |
| Fake provider success | credentials written; subscription ACTIVE (`tests/test_provisioning.py`) |
| Fake provider 5xx / timeout | sub FAILED, payment preserved, retry succeeds |
| Provision twice | provider called once; no duplicate resource |
| Custom code with capability off | Ruijie-generated fallback, `custom_code_status=generated_fallback` |
| `ruijie.enabled=false` | RecordingProvider; no HTTP |
| Token `code=4` fixture | refresh then retry once |
| Capability kick false | skip kick command |

Contract fixtures derived from API Manual examples (sanitized) under `backend/tests/fixtures/ruijie/`.

---

## 5b. Client & traffic sync tests (`tests/test_usage_sync.py`)

| Case | Expect |
| --- | --- |
| New MAC | device created on the mapped subscription, marked online |
| Existing MAC | updated in place; no duplicate device row |
| MAC mapping via portal identity | `userName` → credential → subscription |
| Known MAC after renewal | usage follows the customer's current subscription |
| Unknown MAC / unknown identity | stored with `subscription_id=NULL`; never guessed |
| Multiple devices | 3 GB + 2 GB = 5 GB on the subscription |
| Cumulative counters | repolling a session does not double count; new session adds |
| Duplicate traffic | identical sample stored once (fingerprint), counted as duplicate |
| Missing MAC / counters / malformed row | rejected with a reason; presence still recorded |
| Unverified counter unit | sample stored raw, worth 0 MB, `used_mb` unchanged |
| Paging | stops on the first partial page |
| Job run | records attempt, success, duration, processed/rejected counters |
| Sync failure | run `failed` with error; no traffic written |
| Timeout | run `failed`; previously computed usage intact |
| Retry | next run succeeds; `failure_count` retained in status |
| Capability disabled | run `succeeded` with `skipped_reason`, rows 0 |
| Scheduler | interval read from `STA_SYNC_SECONDS`; no threads when `WORKER_ENABLED=false` |
| Manual import fallback | `traffic_logs` MAC sums produce an `import_mac_sum` snapshot |
| Isolation | live sync writes no `traffic_logs` rows |

Admin job endpoints and their authorization are covered in `tests/test_v15_api.py`.

---

## 5c. Enforcement tests (`tests/test_enforcement.py`)

| Case | Expect |
| --- | --- |
| Exact quota limit (`used == quota`) | cutoff to `quota_exhausted`, one notification, one audit event |
| Exceeded quota | cutoff; `remaining_mb` negative |
| Under quota | no state change, no audit event |
| Expiry (`now >= ends_at`) | cutoff to `expired` |
| Unlimited plan | quota never triggers; expiry still does |
| Simultaneous expiry + quota | both reasons audited; status `expired` (time outranks data) |
| Exhausted then expires | escalates to `expired` |
| Repeated enforcement | second call `changed=False`; one audit, one notification, one Ruijie call |
| Voucher revoke | `mechanism=not_documented`, `performed=False`, cutoff still applied |
| Account revoke | documented delete called once; `provider_status=revoked` |
| Revoke capability off | intent recorded; `revoke_pending` |
| Failed Ruijie enforcement | `enforcement.revoke_failed` audited, error stored, customer still cut off |
| Admin retry revoke | forced retry succeeds after an earlier failure |
| Disconnect unsupported | `supported=False`, device status untouched |
| Disconnect enabled | kick attempted, device `disconnect_requested` |
| Expiry / quota jobs | enforce with no request involved; each scans only its own condition |
| Soft alert job (`subscription_alerts`) | quota_warning/critical/danger + expiry_approaching; idempotent; no status change |
| Repeated scan | second scan enforces nothing |
| Successful restoration | verified read-back → `active`, `access_restored` notification |
| Failed restoration (absent credential) | refused **and** demoted to `pending_provision` / FAILED |
| Restoration on payment record alone | refused (`payment_unconfirmed`) |
| Restoration before provisioning | refused (`not_provisioned`) |
| Verification unsupported / transport error | allowed but recorded as unverified; credential not condemned |
| Third-device attempt | `409 device_limit` naming the occupied slots |
| Device release | slot freed, `network_disconnected=False`, third device then accepted |
| Release with kick enabled | kick attempted, `network_disconnected=True` |
| Cut-off subscription | new device refused (`subscription_inactive`, `can_renew`) |
| Access state | exhausted status, reasons, renewal offer, honest capability flags |

Endpoint behaviour and authorization are covered in `tests/test_v15_api.py`
(`test_enforcement_endpoints`, plus device limit/release in the pipeline test).

---

## 5d. Payment state machine (`tests/test_payment_state.py`)

| Case | Expect |
| --- | --- |
| Happy path | PENDING→…→COMPLETED; subscription stays `pending_provision` (not ACTIVE) |
| VERIFIED without subscription | legal; zero subscription rows |
| Invalid transitions | `409 invalid_state`; status unchanged |
| Same-status no-op | no duplicate audit transition |
| REJECTED / FAILED / PROVISIONING_FAILED→retry | terminals and retry edge work |
| Draft before VERIFIED | refused (`not_verified`) |
| Same `transaction_reference` | returns existing row |
| Same `idempotency_key` | returns existing row |
| Audit trail | every step has from/to, timestamp, actor |

---

## 6. Frontend tests

| Case | Expect |
| --- | --- |
| Customer route guard | redirect if no customer JWT |
| Admin nav | Uploads/Traffic/Vouchers still present |
| Disconnect copy | when kick unsupported, UI does not promise instant kick |
| Checkout | Paystack vs Manual paths |
| Credential reveal | masked by default |

---

## 7. E2E smoke (Playwright)

**Env:** test SQLite; Paystack mock or sandbox; Ruijie RecordingProvider.

1. Admin login → existing voucher page loads.  
2. Customer register → browse plans → manual pay → admin approve → customer sees active/pending.  
3. With fake provider success fixture: customer sees voucher/account credentials.  
4. Expire subscription via admin force / time travel → customer sees renew CTA.  
5. Accounting: three payments → payout 2× price → UI shows one obligation open.

---

## 8. Live Ruijie lab (separate gate)

Use [`scripts/ruijie-tests/run_all.py`](../../scripts/ruijie-tests/README.md).

| Rule | |
| --- | --- |
| CI default | Do **not** require live credentials |
| Release to prod with `ruijie.enabled=true` | Verification doc must show PASS for auth + provision paths used |
| Behavioral tests 07,17–21 | Mark BLOCKED unless hardware run recorded |
| Never commit `.env` or raw tokens | Sanitize into `RUIJIE_VERIFICATION.md` |

Map lab IDs to product risks:

| Lab test | Product impact if BLOCKED |
| --- | --- |
| 01 auth | Cannot enable provider |
| 03 custom code | Fallback generator only |
| 08–11 accounts | Unlimited plans blocked / revoke uncertain |
| 17 kick | Disconnect = request-only UX |
| 19–20 exhaust/expire | Rely on package + NetManager status; lab needed for confidence |

---

## 9. Security tests

- Customer cannot read another customer’s payments/subs.
- Admin endpoints require admin role.
- Webhook without signature fails.
- Responses never include `password` / `secret` / Paystack secret / Ruijie secret.
- Upload proof path cannot traverse directories.

---

## 10. Performance / resilience (light)

- Outbox drain 100 PROVISION jobs with fake provider < agreed budget.
- Expiry scanner handles N subscriptions without locking SQLite forever (batch).
- Import + outbox concurrent: document single-writer expectation (baseline R17).

---

## 11. Definition of done (per milestone)

1. Automated tests listed for that milestone merged and green.  
2. V1.00 regression subset green.  
3. No new secrets in git.  
4. Docs updated if flags/behavior changed.  
5. Commit checkpoint created as in BUILD_PLAN.  
6. If Ruijie involved: flags match verification evidence.

---

## 12. CI skeleton (target)

```text
lint → pytest (unit+api) → vitest → playwright smoke
ruijie-lab: manual/workflow_dispatch with secrets
```

---

*End of test plan.*
