# Background jobs — NetManager V1.5

**Code:** `backend/app/jobs/` (handlers, interval scheduler), started from
`app/main.py` lifespan when `WORKER_ENABLED=true`.
**Admin UI:** `/admin/jobs` (statuses, config, runs, Run Job Now).
**API:** `GET /api/v1/admin/jobs`, `GET .../jobs/runs`, `GET .../jobs/config`,
`POST .../jobs/{name}/run`.

Jobs run **inside the API process** on daemon threads. They do not depend on the
frontend remaining open. If `WORKER_ENABLED=false` (default in `.env.example`),
only manual **Run Job Now** / **Enforce Now** paths execute work.

---

## Registered job types

| Job name | Handler | Interval | What it does |
| --- | --- | --- | --- |
| `ruijie_sta_sync` | `handlers/sta_sync.py` | `STA_SYNC_SECONDS` (120) | Pulls live STA / traffic samples into usage. **No-op** unless `RUIJIE_ENABLED` and `RUIJIE_LIVE_STA_SYNC` are true. |
| `subscription_expiry_scanner` | `handlers/enforcement.py` | `EXPIRY_SCAN_SECONDS` (60) | Hard cutoff when `now >= ends_at` → `expired` + revoke attempt + `subscription_expired` notification. |
| `quota_enforcer` | `handlers/enforcement.py` | `EXPIRY_SCAN_SECONDS` | Hard cutoff when `used_mb >= quota_mb` → `quota_exhausted` + revoke attempt + `quota_exhausted` notification. Also triggered inline when usage is recorded. |
| `subscription_alerts` | `handlers/alerts.py` | `EXPIRY_SCAN_SECONDS` | Soft alerts only (status unchanged): quota bands + expiry approaching. |

Ruijie provisioning / mutations stay gated (`RUIJIE_ALLOW_MUTATIONS`, etc.). This
doc does not enable live Ruijie calls.

---

## Soft alert rules (`subscription_alerts`)

Thresholds come from settings (same knobs as admin Settings / env):

| Event | When |
| --- | --- |
| `quota_warning` | usage % ≥ `QUOTA_WARNING_THRESHOLD` (80) |
| `quota_critical` | usage % ≥ `QUOTA_CRITICAL_THRESHOLD` (90) |
| `quota_danger` | usage % ≥ `QUOTA_DANGER_THRESHOLD` (95) |
| `expiry_approaching` | `ends_at` within `EXPIRY_WARNING_HOURS` (24) and still in the future |

Only the **highest** crossed quota band is emitted on a given scan (so a jump to
96% yields `quota_danger` only). Escalation across scans still works: warning →
critical → danger each fire once. Dedupe is per subscription + event type via
`audit_events` (`entity_type=subscription`).

Hard cutoff notifications (`quota_exhausted`, `subscription_expired`) remain in
the enforcement service — not duplicated here.

---

## Notification triggers (customer in-app)

| Trigger | Source | Event type |
| --- | --- | --- |
| Quota warning / critical / danger | `subscription_alerts` job | `quota_warning`, `quota_critical`, `quota_danger` |
| Expiry approaching | `subscription_alerts` job | `expiry_approaching` |
| Quota exhausted | `quota_enforcer` / usage path | `quota_exhausted` |
| Subscription expired | `subscription_expiry_scanner` | `subscription_expired` |
| Payment approved | `confirm_payment` | `payment_confirmed` |
| Payment rejected | `reject_payment` | `payment_rejected` |
| Payment awaiting review | manual submit path | `payment_pending_review` |

Email/SMS delivery is out of scope (in-app + audit only).

---

## What remains manual / operator-controlled

- Flip `WORKER_ENABLED=true` for scheduled ticks (otherwise use Run Job Now).
- Enable Ruijie live sync / mutations only after lab verification.
- Admin **Enforce Now** / subscription force-expire / restore remain available
  for one-off ops; they are not required for normal cutoff if the worker is on.
- Payment approve/reject is still an admin action (notifications fire from that
  path, not from a cron).
