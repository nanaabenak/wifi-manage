# NetManager V1.5 — Infrastructure & Deployment Foundation

**Status:** Infrastructure planning + repository prep (no business-logic implementation).  
**Date:** 2026-08-09  
**Inputs:** V1.00 baseline, architecture/build plans, Ruijie verification (**BLOCKED** for live enable).  
**Repo state at write time:** branch `v1.5` (local), remote `origin` → GitHub `nanaabenak/wifi-manage`; `main` holds V1.00 commit `c54da09`.

---

## 1. Architecture (deployment view)

```text
                     ┌─────────────────────────┐
                     │   Clients (browser)     │
                     └───────────┬─────────────┘
                                 │ HTTPS
                     ┌───────────▼─────────────┐
                     │  Vercel (SPA frontend)  │
                     │  Vite/React static      │
                     │  ONLY public config     │
                     └───────────┬─────────────┘
                                 │ HTTPS API
              ┌──────────────────▼──────────────────┐
              │  Backend host (Render — chosen)      │
              │  ┌──────────────┐  ┌──────────────┐ │
              │  │ FastAPI Web  │  │ Worker proc  │ │
              │  │ uvicorn      │  │ outbox+cron  │ │
              │  └──────┬───────┘  └──────┬───────┘ │
              └─────────┼─────────────────┼─────────┘
                        │                 │
           ┌────────────▼──┐   webhooks   │
           │ Supabase PG   │◄─────────────┘
           │ (production)  │
           └───────────────┘
                        │
         ┌──────────────┼──────────────┐
         ▼              ▼              ▼
   Ruijie Cloud    Paystack API    SMTP (optional)
```

### Component summary

| Component | Provider | Role |
| --- | --- | --- |
| Frontend | **Vercel** | Host built SPA; SPA routes; env for **public** API/Paystack keys only |
| API | **Render Web Service** | FastAPI (`uvicorn`); JWT auth; webhooks; uploads |
| Worker | **Render Background Worker** | Outbox, expiry/quota scanners, Ruijie sync, notifications |
| Database | **Supabase PostgreSQL** (prod/staging); **Docker PostgreSQL** (dev) | Single SQLAlchemy dialect (`postgresql+psycopg://…`) |
| Secrets | Host env panels + GitHub Actions secrets | Never in frontend repo or Vercel “secret” for Ruijie/Paystack **secret** keys |
| Source | **GitHub** | `main` = production-ready; `v1.5` = integration; `feature/*` = work |

**Vercel does not run** Ruijie sync, quota enforcement, payment webhooks, or provisioning retries. Those belong on the always-on backend/worker.

---

## 2. Backend hosting decision

### Finding
The V1.00 repository does **not** specify any backend host (no Dockerfile, Render/Railway/Fly config, or Procfile).

### Decision (default for V1.5)
**Render.com**

| Process | Render type | Start command (target) |
| --- | --- | --- |
| API | Web Service | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Worker | Background Worker | `python -m app.jobs.worker` *(module delivered in later build milestones; stub documented now)* |

**Why Render (vs Vercel-only / vs alternatives):**

- Native split of **web** + **background worker** (matches Architecture outbox/scanners).
- Long-lived processes (not serverless request timeouts).
- Simple env injection; health checks; logs.
- Works with **external** Supabase Postgres (no need for Render Postgres).
- Lower ceremony than raw VPS for the current team size.

**Alternatives evaluated (not selected as default):**

| Option | Pros | Cons for NetManager V1.5 |
| --- | --- | --- |
| Railway | Easy multi-service | Similar capability; team standardizes on one — Render documented first |
| Fly.io | Strong containers | More ops for two processes + volumes |
| Vercel serverless FastAPI | Same vendor as FE | Poor fit for workers, uploads, long jobs, webhooks reliability |
| Single VPS (Docker) | Full control | More patching/ops; keep as escape hatch |

**Unresolved:** final paid Render plan size, region (prefer close to Supabase region + African Paystack latency), and whether staging shares one Render account with isolated services.

Blueprint file (declarative, not yet deployed): [`render.yaml`](../../render.yaml).

---

## 3. Development environment

### Goals
- Frontend Vite + backend uvicorn via existing `./start.sh` (V1.00 preserved).
- Optional local PostgreSQL via Docker Compose for V1.5 DB work (**does not replace SQLite until M0 switches `DATABASE_URL`**).
- Secrets only in untracked `.env` files.

### Local topology

| Service | Default |
| --- | --- |
| Frontend | `http://localhost:5173` (proxies `/api` → `:8000`) |
| Backend | `http://localhost:8000` |
| Postgres (optional) | `localhost:5432`, DB `netmanager`, user/pass from compose |
| SQLite (V1.00 current) | `backend/data/network_manager.db` |

### Commands

```bash
# V1.00-compatible (SQLite) — preferred until DB migration milestone
./start.sh

# Optional Postgres for V1.5 prep
docker compose up -d postgres
# then set DATABASE_URL in backend/.env (untracked) — do not commit
```

### Dev prerequisites
- Python 3.11+ / Node 20+
- Docker (optional, for Postgres)
- Git

Worker loop is **not** required for V1.00 daily use; when jobs exist, run a second process locally:

```bash
cd backend && source venv/bin/activate
# future: python -m app.jobs.worker
```

---

## 4. Staging environment

| Piece | Staging approach |
| --- | --- |
| Frontend | Vercel **Preview** deployments from `v1.5` / PRs **or** a dedicated `staging` Vercel project |
| Backend | Separate Render services: `netmanager-api-staging`, `netmanager-worker-staging` |
| Database | Separate Supabase project (or separate Postgres database) — **never** share prod data |
| Paystack | Paystack **test** keys |
| Ruijie | Lab AppID/Secret; `RUIJIE_ENABLED=false` until verification PASS |
| URLs | e.g. `https://staging-app…vercel.app`, `https://netmanager-api-staging.onrender.com` |

Staging webhooks: Paystack test dashboard → `https://<staging-api>/api/v1/webhooks/paystack`.

---

## 5. Production environment

| Piece | Production |
| --- | --- |
| Frontend | Vercel production project from `main` (or release tags) |
| Backend | Render Web Service (prod) |
| Worker | Render Background Worker (prod) |
| Database | Supabase PostgreSQL (prod project) |
| Paystack | **Live** keys |
| Ruijie | Production Cloud credentials; capability flags per lab evidence |
| Domains | Custom domain FE + API (`api.example.com`) with TLS |
| Backups | Supabase PITR/backups enabled; upload storage strategy TBD |

---

## 6. Vercel responsibilities

**Does:**

- Build `frontend` (`npm run build`)
- Host static assets + SPA fallback rewrites
- Inject **public** env: `VITE_API_BASE_URL`, `VITE_PAYSTACK_PUBLIC_KEY`, `VITE_APP_ENV`
- Preview deploys for PRs

**Does not:**

- Hold `PAYSTACK_SECRET_KEY`, Ruijie `APPID`/`SECRET`, `DATABASE_URL`, `SECRET_KEY`, Fernet keys
- Run FastAPI, workers, Alembic, or receive Paystack webhooks (point webhooks at backend)

Config scaffold: [`frontend/vercel.json`](../../frontend/vercel.json).

---

## 7. Backend hosting responsibilities (Render)

**Web service:**

- Serve FastAPI routes including future Paystack webhooks
- File uploads (temporary) — plan durable object storage before large prod traffic
- CORS allowlist: Vercel prod + staging origins only

**Worker:**

- `provider_outbox` dispatch
- Subscription expiry / quota scanners
- Ruijie STA sync (when enabled)
- Notification delivery
- Paystack reconciliation

**Shared:**

- Same Docker/build context / `backend` root
- Same `DATABASE_URL` (Supabase)
- Same capability flags
- Health: `GET /api/health` for web; worker liveness via logs/metrics

---

## 8. Supabase responsibilities

**Use Supabase for:**

- Managed **PostgreSQL** (primary datastore)
- Connection string for API + worker (`DATABASE_URL`)
- Dashboard, backups, observability

**Do not use Supabase (initially) for:**

- Supabase Auth as primary NetManager auth (app keeps its own JWT for admin/customer — Architecture decision)
- Exposing tables via Supabase Data API / anon key to the browser

**RLS note:** Even if the Data API is unused, prefer enabling RLS on `public` tables as defense-in-depth when schema lands (future M0+). Until then, restrict DB credentials to backend only (`service`-style connection; never ship DB password to Vercel).

**Local parity:** App uses SQLAlchemy + Alembic against Postgres URL identically for Docker Postgres and Supabase — **no** `if supabase:` business branches.

---

## 9. Background worker responsibilities

Documented job classes (from Architecture; implemented in later milestones):

| Job | Cadence |
| --- | --- |
| Outbox dispatcher | seconds |
| Subscription expiry scanner | ~1 min |
| Quota enforcer | on usage events + periodic |
| Ruijie STA sync | configurable |
| Notification delivery | continuous |
| Paystack reconciliation | hourly |

**Deployment rule:** Worker must be a **separate process** from uvicorn reload/web. Do not rely on FastAPI `BackgroundTasks` alone for production reliability (V1.00 import tasks may remain in-process until migrated).

---

## 10. Environment variables

### 10.1 Naming rules

- Backend/worker: plain `NAME` in process env.
- Frontend (Vite): only `VITE_*` (bundled into browser — **public**).
- Never prefix secrets with `VITE_`.
- Provide examples only in `*.env.example`; real values untracked.

### 10.2 Database

| Variable | Dev | Staging/Prod | Notes |
| --- | --- | --- | --- |
| `DATABASE_URL` | SQLite (current) or `postgresql+psycopg://…` | Supabase URI | Prefer SQLAlchemy form with `psycopg` v3 |
| `DB_SSL_REQUIRE` | false | true | Document for Supabase |

### 10.3 Backend / app

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | JWT signing — strong random in staging/prod |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Token TTL |
| `ALGORITHM` | `HS256` |
| `HOST` / `PORT` | Bind (Render sets `PORT`) |
| `CORS_ORIGINS` | Comma-separated allowed FE origins |
| `APP_ENV` | `development` \| `staging` \| `production` |
| `CREDENTIALS_FERNET_KEY` | Encrypts stored network credentials at rest; **required** before account provisioning can store a password |
| `DEFAULT_ADMIN_USERNAME` / `DEFAULT_ADMIN_PASSWORD` | Seed only; force change in prod |
| `OWNER_SHARE_PERCENT` | Accounting default (future) |

### 10.4 Frontend (Vercel / Vite)

| Variable | Purpose |
| --- | --- |
| `VITE_API_BASE_URL` | Absolute API URL in cloud (`https://api…`); empty/relative `/api` OK in local proxy mode |
| `VITE_PAYSTACK_PUBLIC_KEY` | Paystack **public** key |
| `VITE_APP_ENV` | `development` \| `staging` \| `production` |

### 10.5 Ruijie (backend/worker only)

| Variable | Purpose |
| --- | --- |
| `RUIJIE_ENABLED` | Master switch (default `false`) |
| `RUIJIE_CLOUD_URL` | e.g. `https://cloud-as.ruijienetworks.com` |
| `RUIJIE_APPID` / `RUIJIE_SECRET` | API credentials |
| `RUIJIE_GROUP_ID` | Default network group (optional global) |
| `RUIJIE_CUSTOM_VOUCHER_CODES` | Capability flag |
| `RUIJIE_ACCOUNT_DELETE_REVOKE` | Capability flag |
| `RUIJIE_CLIENT_KICK` | Capability flag (default false) |
| `RUIJIE_LIVE_STA_SYNC` | Capability flag |
| `RUIJIE_TRUST_USED_QUOTA` | Capability flag |

Lab scripts additionally use `scripts/ruijie-tests/.env` (gitignored) — never production secrets there in commits.

### 10.6 Paystack (backend/worker only for secrets)

| Variable | Where |
| --- | --- |
| `PAYSTACK_ENABLED` | backend |
| `PAYSTACK_SECRET_KEY` | backend/worker **only** |
| `PAYSTACK_PUBLIC_KEY` | backend (optional) + `VITE_PAYSTACK_PUBLIC_KEY` |
| `PAYSTACK_WEBHOOK_SECRET` | if used |
| `PUBLIC_API_BASE_URL` | backend — absolute URL for webhook registration / callbacks |

### 10.7 Worker

| Variable | Purpose |
| --- | --- |
| `WORKER_ENABLED` | `true` on worker dyno — starts the interval scheduler (`app/jobs/`) |
| `OUTBOX_POLL_SECONDS` | Dispatcher interval |
| `EXPIRY_SCAN_SECONDS` | Interval for both enforcement jobs — expiry scanner and quota enforcer ([`ENFORCEMENT.md`](./ENFORCEMENT.md)) |
| `STA_SYNC_SECONDS` | STA sync interval (re-read each tick) |
| `RUIJIE_SYNC_PAGE_SIZE` / `RUIJIE_SYNC_MAX_PAGES` | STA paging bounds |
| `RUIJIE_TRAFFIC_UNIT` | `unknown` \| `bytes` \| `kb` \| `mb` \| `gb` — see [`TRAFFIC_SYNC.md`](./TRAFFIC_SYNC.md) |

The scheduler currently runs inside the API process; setting `WORKER_ENABLED=true` on more
than one replica means each replica syncs. Run it on exactly one process until a leader
lock exists.

### 10.8 Example files in repo

- [`backend/.env.example`](../../backend/.env.example) — expanded template
- [`frontend/.env.example`](../../frontend/.env.example) — public Vite vars
- [`scripts/ruijie-tests/.env.example`](../../scripts/ruijie-tests/.env.example) — lab only
- [`docker-compose.yml`](../../docker-compose.yml) — local Postgres

---

## 11. GitHub workflow

### Branches

| Branch | Role |
| --- | --- |
| `main` | Production-ready / V1.00 baseline and future releases |
| `v1.5` | Integration branch for V1.5 milestones |
| `feature/<milestone>-short-name` | e.g. `feature/m0-alembic-flags` |
| `fix/<area>` | Hotfixes from main when needed |

### Rules

1. Do not commit on dirty unknown state — status + recent log first ([`AGENT_RULES.md`](../../AGENT_RULES.md)).
2. Milestone end = commit checkpoint (message from Build Plan).
3. PR: `feature/*` → `v1.5`; release: `v1.5` → `main` when ready.
4. Protect `main` (required checks) once CI exists.
5. **Never** commit: `.env`, Paystack secrets, Ruijie secrets, customer data dumps.

### Security finding (current repo)

`backend/.env` is **tracked in Git history** on `main`/`v1.5` tip. Infrastructure prep adds root `.gitignore` and recommends:

```bash
git rm --cached backend/.env
# rotate SECRET_KEY and any exposed secrets
# commit: chore: stop tracking backend.env secrets
```

Do **not** rewrite history unless explicitly ordered; rotating secrets after untracking is mandatory.

### CI (scaffold)

[`.github/workflows/ci.yml`](../../.github/workflows/ci.yml): lint/test backend + frontend build on PRs. No live Ruijie/Paystack.

---

## 12. Deployment workflow

### Frontend (Vercel)

1. Import GitHub repo; Root Directory = `frontend`.
2. Build: `npm run build`; Output: `dist`.
3. Set `VITE_API_BASE_URL` to Render API origin.
4. Production branch: `main` (or explicit promote from `v1.5`).

### Backend (Render)

1. Connect GitHub; root `backend` (or monorepo root with start command `cd backend && …`).
2. Build: `pip install -r requirements.txt` (+ future `psycopg`).
3. Start: uvicorn as above.
4. Set env vars from §10; attach to Supabase.
5. Deploy worker as second service, same image/build, different start command.

### Order for first cloud bring-up

1. Create Supabase project → copy DB URL.  
2. Deploy API (health green).  
3. Deploy worker (idle OK until jobs exist).  
4. Deploy Vercel FE pointing at API.  
5. Register Paystack webhook to API (test mode on staging).  
6. Keep `RUIJIE_ENABLED=false` until lab PASS.

**This agent does not perform production deploy.**

---

## 13. Database migration workflow

**Implemented:** Alembic in `backend/alembic/` — see [`DATABASE_MIGRATIONS.md`](./DATABASE_MIGRATIONS.md).

| Env | Practice |
| --- | --- |
| Dev | `docker compose up -d postgres` (host **5433**); `alembic upgrade head` |
| Staging/Prod | Same Alembic revisions against Supabase; run as Render release/one-off **before** traffic |
| SQLite V1.00 | `init_db()` `create_all` still adds tables on boot; stamp Alembic when aligning |

**Data migration:** SQLite → Postgres export/import remains a **separate** ops task (U5).

---

## 14. Security considerations

1. Untrack and rotate any secret that lived in `backend/.env` in git.  
2. Split public vs secret env rigorously (Vercel vs Render).  
3. CORS allowlist; no `*` with credentials in prod.  
4. Webhook signature verification on Paystack (app milestone).  
5. Supabase credentials only on backend/worker.  
6. Provider credentials are encrypted at rest with `CREDENTIALS_FERNET_KEY`; provisioning refuses to store a secret without it.  
7. Admin default password must change; disable seed password in prod when possible.  
8. Upload size limits and future object storage (S3/R2) before heavy prod use.  
9. Ruijie tokens in query strings — prefer TLS-only logging redaction (lab sanitizer patterns).  
10. Capability flags default deny for unverified Ruijie enforcement.

---

## 15. Unresolved infrastructure decisions

| ID | Question | Notes |
| --- | --- | --- |
| U1 | Render vs Railway final vendor | Default Render; confirm billing/region |
| U2 | Supabase region selection | Match user geography + Paystack |
| U3 | Staging = Vercel Preview vs fixed staging project | Prefer fixed staging API URL for webhooks |
| U4 | Object storage for uploads/manual payment proofs | Local disk OK for V1.00 only |
| U5 | SQLite→Postgres cutover method and downtime | Needed before prod V1.5 data |
| U6 | Custom domains and TLS DNS | Ops |
| U7 | Observability (Sentry, log drain) | Not selected |
| U8 | Whether to use Supabase Storage | Optional later |
| U9 | Worker packaging (`python -m app.jobs.worker`) exact entry | Lands with job implementation |
| U10 | Git history purge of committed `.env` | Optional advanced; rotate secrets first |

---

## 16. Repository prep delivered with this document

| Path | Purpose |
| --- | --- |
| `docs/v1.5/INFRASTRUCTURE.md` | This file |
| `docker-compose.yml` | Local PostgreSQL only |
| `render.yaml` | Render blueprint (API + worker placeholders) |
| `frontend/vercel.json` | SPA rewrites for Vercel |
| `frontend/.env.example` | Public Vite env template |
| `backend/.env.example` | Expanded backend env template |
| `.gitignore` | Secrets, venv, node_modules, pyc, data dumps |
| `.github/workflows/ci.yml` | Basic CI scaffold |

**Explicitly not done:** Alembic implementation, schema migration, Paystack/Ruijie code, UI, production deploy, changing default `DATABASE_URL` away from SQLite.

---

## 17. Validation checklist (Agent 5)

| Check | Result |
| --- | --- |
| Existing app still starts | **PASS** — `uvicorn` + `GET /api/health` → 200 `{"status":"healthy","version":"1.0.0"}` |
| Existing tests still pass | **PASS** — `PYTHONPATH=. pytest` → 1 passed |
| Frontend build | **PASS** — `npm run build` (tsc + vite) |
| Backend can run | unchanged default SQLite `DATABASE_URL` |
| Git status | Infra files untracked; `backend/.env` **removed from index** (`git rm --cached`); local `.env` retained; **rotate secrets** before any public push (U10) |
| V1.00 behavior preserved | No application business-logic changes; scaffolding + docs only |

---

*End of infrastructure foundation document.*
