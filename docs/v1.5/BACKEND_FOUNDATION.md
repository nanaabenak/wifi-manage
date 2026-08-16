# NetManager V1.5 — Backend API Foundation

**Status:** Implemented (Agent 7).  
**Scope:** Routes → services → provider stubs. No live Ruijie HTTP. No Paystack HTTP. No new UI.

## Package layout

```text
backend/app/
  api/v1/routers/     # HTTP: auth, customers, plans, payments, …
  services/           # business logic + state transitions
  providers/
    network/          # NetworkAccessProvider + RecordingNetworkProvider
    payments/         # DisabledPaystackProvider stub
  jobs/               # run_job + job_runs history, interval scheduler, handlers
  schemas/v15.py
  core/deps.py        # admin + customer JWT
```

## Endpoints (prefix `/api/v1`)

| Area | Methods |
| --- | --- |
| Customers | `POST /customers/register`, `/login`, `/logout`, `/password-reset/request`, `/password-reset/confirm`, `GET/PATCH /customers/me`, `POST /me/password`, `GET /me/sessions` |
| Admin auth | `POST /auth/login`, `/auth/logout`, `/auth/change-password`, `GET /auth/me`, `/auth/sessions` |
| Admin customers | `GET /admin/customers`, `PATCH /admin/customers/{id}` |
| Plans | `GET /plans`; admin `GET/POST /admin/plans`, `PATCH /admin/plans/{id}` |
| Payments | `POST /payments/manual`, `POST /payments/paystack/initialize` (503), `GET /payments/me`; admin approve/reject |
| Subscriptions | customer list/active/get, `GET /subscriptions/{id}/credential` (owner-only reveal), `GET /subscriptions/{id}/access` (cutoff state + renewal offer); admin list, retry-provision, force-expire, activate, `enforce`, `retry-revoke`, `restore` ([`ENFORCEMENT.md`](./ENFORCEMENT.md)) |
| Devices | list/upsert/disconnect/release under `/devices/subscription/{id}` — release frees one of the two concurrent slots |
| Usage | summary + snapshots + `GET /usage/subscription/{id}/breakdown` (per-device) |
| Jobs (admin) | `GET /admin/jobs`, `/admin/jobs/runs`, `/admin/jobs/config`, `POST /admin/jobs/{name}/run`, `GET /admin/traffic/unattributed` ([`TRAFFIC_SYNC.md`](./TRAFFIC_SYNC.md)) |
| Accounting | dashboard, obligations, payouts |
| Notifications | list + mark read |
| Audit | `GET /admin/audit` |
| Webhooks | `POST /webhooks/paystack` (503/501 stub) |
| V1.00 | `/auth`, `/vouchers`, `/traffic`, `/uploads`, `/clients` unchanged |

## Provider behavior

- **Ruijie:** `RUIJIE_ENABLED=false` → `RecordingNetworkProvider` writes `provider_outbox`
  only and the subscription stays PENDING. `RUIJIE_ENABLED=true` → `RuijieCloudProvider`
  provisions on payment confirmation ([`PROVISIONING.md`](./PROVISIONING.md)).
- **Paystack:** disabled → 503; `PAYSTACK_ENABLED=true` → 501 until real adapter exists.

## Tests

`pytest` — DB schema + accounting FIFO + API integration (`tests/test_v15_api.py`).
