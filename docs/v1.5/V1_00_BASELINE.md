# NetManager V1.00 — Forensic Technical Baseline

**Document role:** Immutable technical baseline of the production-oriented V1.00 codebase so future agents can extend toward V1.5 without accidentally breaking existing functionality.

**Audit date:** 2026-08-09  
**Repository:** `wifi-manage` (git tag/commit: `c54da09` — “Wifi Manager initial commit--- Version 1.0.0”)  
**App version (runtime):** FastAPI `version="1.0.0"` in `backend/app/main.py`  
**Status legend used below:** `implemented` · `partially implemented` · `planned` · `broken` · `unknown`

> This document describes **what exists and what the code actually does**. It does not prescribe V1.5 design.

---

## 1. Executive summary

NetManager V1.00 is a full-stack **network voucher and traffic management** system. Operators:

1. Upload **client lists** and **traffic logs** (CSV / XLSX).
2. Browse and search **traffic logs** (including unmatched records and MAC totals).
3. Create and manage **bandwidth vouchers** tied to one or more MAC addresses, with usage recalculated from imported traffic.

**Stack:** FastAPI + SQLAlchemy 2 + SQLite (WAL) backend; React 19 + TypeScript + Vite 8 + Tailwind v4 frontend; JWT + bcrypt auth; pandas/openpyxl imports.

**Product surface:** Exactly three authenticated pages — Uploads, Traffic Logs, Voucher Management — plus Login. Larger surfaces (Dashboard, Clients UI, Analytics UI, Reports, Settings, Backup, AI) were **removed from the UI** but leave schemas, models, dependencies, and API remnants.

**Core pipeline (verified):**

```
CSV/XLSX → pandas parse + column normalize
        → traffic_logs (fingerprint dedup)
        → client/device match (MAC → IP → username)   [affects matching UI, NOT voucher math]
        → recalculate_all_vouchers()
        → sum traffic_mb per unique normalized MAC since start_date
        → used_gb / remaining_gb / usage_percentage / status
```

**Critical baseline facts:**

| Fact | Status |
|------|--------|
| Voucher usage is MAC-based against `traffic_logs`, independent of client match | **implemented** |
| Client↔traffic MAC matching does **not** normalize separator formats | **broken / partially implemented** |
| No Ruijie API/SDK integration in code; sample Excel data resembles Ruijie AP exports | Ruijie = **planned/none** (data only) |
| Automated tests cover almost nothing beyond MAC normalization | **partially implemented** |
| Live SQLite DB can contain legacy columns (e.g. `vouchers.expiry_date`) not mapped by current models | **schema drift** |

Local observed DB snapshot at audit time (illustrative, environment-specific): ~111.7k traffic rows, 16 clients, 39 vouchers, 4.3k devices, 84 upload history rows.

---

## 2. Current architecture

### 2.1 High-level

```
┌─────────────────────┐     /api proxy      ┌──────────────────────────────┐
│  React SPA (Vite)   │ ─────────────────► │  FastAPI (uvicorn :8000)     │
│  localhost:5173     │                    │  /api/v1/* + /api/health     │
│  JWT in localStorage│                    │  SQLite WAL  backend/data/   │
└─────────────────────┘                    │  BackgroundTasks imports     │
                                           └──────────────────────────────┘
```

### 2.2 Backend layers

| Layer | Path | Role |
|-------|------|------|
| Entrypoint | `backend/app/main.py` | App, CORS, lifespan `init_db()`, router mount |
| Config | `backend/app/core/config.py` | Settings / env |
| Security / deps | `backend/app/core/security.py`, `deps.py` | JWT, bcrypt, DB session, `get_current_user` |
| Routers | `backend/app/api/v1/routers/*.py` | HTTP surface |
| CRUD | `backend/app/crud/*.py` | DB operations |
| Models | `backend/app/models/*.py` | SQLAlchemy ORM |
| Schemas | `backend/app/schemas/*.py` | Pydantic I/O (+ many unused leftover schemas) |
| Services | `backend/app/services/*.py` | Import, match, usage calculation |
| DB | `backend/app/db/session.py`, `init_db.py` | Engine, WAL pragmas, create_all + voucher column migrate + admin seed |

### 2.3 Frontend layers

| Layer | Path | Role |
|-------|------|------|
| App / routes | `frontend/src/App.tsx` | Router, protected routes |
| API client | `frontend/src/api/client.ts` | Axios + JWT interceptor |
| Layout | `frontend/src/components/layout/*` | Sidebar, Header, shell |
| Context | `frontend/src/context/*` | Auth, Theme, Toast |
| Pages | `frontend/src/pages/*` | Login, Uploads, Traffic, Vouchers |
| Types / utils | `frontend/src/types/index.ts`, `utils/formatters.ts` | Shared types (incl. leftovers), formatting |

### 2.4 Process model

- `start.sh` creates backend venv if needed, installs deps, starts uvicorn (reload) and Vite simultaneously.
- Imports run as FastAPI `BackgroundTasks` with progress in an **in-memory** `import_task_store` (`backend/app/services/import_service.py`).
- No Celery/RQ/cron/alembic migration runners are wired into the app lifecycle. `alembic` is listed in `requirements.txt` but **no project alembic config/migrations were found**.

---

## 3. Repository structure

```
wifi-manage/
├── README.md                          # Quick start
├── PROJECT.md                         # Operator/architecture description (may lag code in places)
├── start.sh                           # Dev launcher
├── docs/v1.5/
│   └── V1_00_BASELINE.md              # This file
├── testData/                          # Sample Ruijie-style Excel exports + Clients.xlsx
├── backend/
│   ├── .env / .env.example
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py
│   │   ├── api/v1/routers/
│   │   ├── core/
│   │   ├── crud/
│   │   ├── db/
│   │   ├── models/
│   │   ├── schemas/
│   │   └── services/
│   ├── data/                          # SQLite DB + reports/ backups/ dirs
│   ├── uploads/                       # Temp upload landing (cleaned after import)
│   └── tests/
└── frontend/
    ├── package.json
    ├── vite.config.ts                 # Proxies /api → :8000
    └── src/
        ├── App.tsx, main.tsx, index.css
        ├── api/, components/, context/, pages/, types/, utils/
```

Also present at runtime/dev: `backend/venv/`, `frontend/node_modules/`, `.venv/` at repo root (not part of app source).

**Duplicate config note:** `backend/app/core/__init__.py` contains a near-full copy of `Settings` instead of re-exporting `config.py` — technical debt / confusion risk. Actual imports use `app.core.config`.

---

## 4. Frontend components/pages

### 4.1 Routes (`frontend/src/App.tsx`) — **implemented**

| Route | Page | Auth |
|-------|------|------|
| `/login` | `pages/Login.tsx` | Public |
| `/` | redirect → `/uploads` | Protected |
| `/uploads` | `pages/Uploads.tsx` | Protected |
| `/traffic` | `pages/TrafficLogs.tsx` | Protected |
| `/vouchers` | `pages/VoucherManagement.tsx` | Protected |
| `*` | redirect → `/uploads` | — |

### 4.2 Layout — **implemented**

- `components/layout/Layout.tsx` — sidebar + header + outlet
- `components/layout/Sidebar.tsx` — Uploads / Traffic Logs / Voucher Management
- `components/layout/Header.tsx` — username, role, logout

### 4.3 Pages (active)

| Page | File | Behavior (verified) | Status |
|------|------|---------------------|--------|
| Login | `Login.tsx` | JWT login via AuthContext; does **not** force password change UI | **implemented** (force-change UI = **not implemented**) |
| Uploads | `Uploads.tsx` | Two dropzones (clients / traffic); polls `/uploads/status/{task_id}`; history table | **implemented** |
| Traffic Logs | `TrafficLogs.tsx` | Summary cards, all/unmatched tabs, search debounce, date filters, MAC-total via analytics | **implemented**; manual match UI = **not present** |
| Voucher Management | `VoucherManagement.tsx` | Stats, search/filter/sort, CRUD modal, detail drawer, export, recalculate-all | **implemented** |

### 4.4 Context — **implemented**

- `AuthContext.tsx` — token + user in `localStorage` (`auth_token`, `auth_user`)
- `ToastContext.tsx` — toasts
- `ThemeContext.tsx` — theme provider (present; product is light-oriented in CSS)

### 4.5 Leftover frontend types (no pages/routers) — **planned / dead**

In `frontend/src/types/index.ts`: Dashboard, Settings, Report, AI, Backup types remain. `recharts` is in `package.json` but no active charts page uses it for the three product pages.

---

## 5. Backend services

| Service | File | Status | Responsibility |
|---------|------|--------|----------------|
| Import | `backend/app/services/import_service.py` | **implemented** | Read CSV/XLSX; detect/hint type; import clients/traffic/vouchers; task progress store; post-traffic voucher recalc |
| Traffic matcher | `backend/app/services/traffic_matcher.py` | **implemented** (MAC format match flawed) | Fingerprints; MAC→IP→username client match; create/link devices; write `traffic_logs` |
| Usage calculation | `backend/app/services/usage_calculation_service.py` | **implemented** | Normalize MACs; sum `traffic_mb`; voucher multi-MAC aggregation |

Supporting CRUD “service-like” modules:

| Module | File | Status |
|--------|------|--------|
| Vouchers CRUD | `backend/app/crud/vouchers.py` | **implemented** |
| Traffic CRUD / analytics | `backend/app/crud/traffic.py` | **implemented** |
| Clients CRUD | `backend/app/crud/clients.py` | **implemented** (API exists; no Clients UI) |
| Devices CRUD | `backend/app/crud/devices.py` | **implemented** |

**Background jobs:** Only FastAPI `BackgroundTasks` for file import. No scheduled workers. Task state is process-local memory (`import_task_store`).

---

## 6. Database model

### 6.1 Tables (SQLAlchemy models)

| Table | Model file | Purpose | Status |
|-------|------------|---------|--------|
| `admin_users` | `models/admin.py` | Admin login accounts | **implemented** |
| `clients` | `models/client.py` | Imported network accounts | **implemented** |
| `devices` | `models/device.py` | MAC/IP devices under clients | **implemented** |
| `traffic_logs` | `models/traffic.py` | Session traffic rows | **implemented** |
| `vouchers` | `models/voucher.py` | Customer vouchers + stored usage | **implemented** |
| `upload_history` | `models/upload.py` | Import batch metadata | **implemented** |
| `settings` | `models/setting.py` | Key-value settings table | **planned/legacy** — table created; **no router** uses it |

### 6.2 Voucher fields (current model)

From `backend/app/models/voucher.py`:

- `voucher_code` (unique), `client_name`, `amount`
- `quota_gb`, `used_gb`, `remaining_gb`, `usage_percentage`
- `start_date`, `mac_addresses` (JSON text array)
- `status` ∈ `active` \| `nearly_full` \| `full` \| `exceeded`
- `notes`, `assigned_client_id` (optional FK → `clients`)
- `created_at`, `updated_at` (TimestampMixin)

`Voucher.recalculate()` derives remaining/%/status from `quota_gb` + `used_gb` with thresholds ≥80 nearly_full, ==100 full, >100 exceeded.

### 6.3 Traffic log fields

`client_id`, `device_id`, `username`, `mac_address`, `ip_address`, `ssid`, `access_point`, `online_time`, `offline_time`, `duration`, `traffic_mb`, unique `fingerprint`, `upload_batch_id`, `created_at`.

### 6.4 Initialization / migration

`backend/app/db/init_db.py`:

1. `Base.metadata.create_all`
2. SQLite `ALTER TABLE` adds missing `client_name`, `amount`, `mac_addresses` if absent
3. Seeds default admin if missing (`DEFAULT_ADMIN_*`)

**Schema drift (observed on live DB):** Physical `vouchers` table still had legacy `expiry_date` + index `ix_vouchers_status_expiry` while the current ORM model does **not** map `expiry_date`. Future agents must not assume ORM == physical SQLite without inspecting both.

### 6.5 Engine pragmas

`backend/app/db/session.py`: WAL, `synchronous=NORMAL`, cache, foreign_keys ON, temp_store MEMORY, mmap.

---

## 7. API endpoint inventory

Base: `/api/v1`  
Health: `GET /api/health` → `{status, version}` — **implemented**, unauthenticated.

All `/api/v1` business routes require `HTTPBearer` JWT via `get_current_user` **except** `POST /auth/login`.

### 7.1 Auth — `routers/auth.py` — **implemented**

| Method | Path | Notes |
|--------|------|-------|
| POST | `/auth/login` | JWT; returns `must_change_password` |
| POST | `/auth/change-password` | Authenticated |
| GET | `/auth/me` | Current admin |

### 7.2 Uploads — `routers/uploads.py` — **implemented**

| Method | Path | Notes |
|--------|------|-------|
| POST | `/uploads?file_type=` | Accepts `.csv/.xlsx/.xls`; queues background import |
| GET | `/uploads/status/{task_id}` | In-memory progress |
| GET | `/uploads/history` | Paginated `upload_history` |

`file_type` hint: `clients` \| `vouchers` \| `traffic` (UI only sends clients/traffic).

### 7.3 Traffic — `routers/traffic.py` — **implemented**

| Method | Path | UI usage |
|--------|------|----------|
| GET | `/traffic` | TrafficLogs page |
| GET | `/traffic/unmatched` | TrafficLogs unmatched tab |
| POST | `/traffic/unmatched/{traffic_id}/match` | **API only** — no UI |
| GET | `/traffic/analytics` | Summary total + MAC total (`group_by=total`) |
| GET | `/traffic/top-consumers` | **API only** |
| GET | `/traffic/by-ap` | **API only** |
| GET | `/traffic/by-ssid` | **API only** |

### 7.4 Vouchers — `routers/vouchers.py` — **implemented**

| Method | Path | Notes |
|--------|------|-------|
| GET | `/vouchers/stats` | Dashboard stats |
| GET | `/vouchers/export` | CSV content; `format=xlsx` still emits CSV-like body (**partially implemented**) |
| GET | `/vouchers` | Paginated list/filters/sort |
| POST | `/vouchers/recalculate-all` | Full recalc |
| GET | `/vouchers/{id}` | Detail + per-MAC usage |
| POST | `/vouchers` | Create (requires ≥1 MAC, quota>0) |
| PUT | `/vouchers/{id}` | Update |
| DELETE | `/vouchers/{id}` | Delete |

### 7.5 Clients — `routers/clients.py` — **implemented API / no product UI**

| Method | Path | Notes |
|--------|------|-------|
| GET | `/clients` | List + stats |
| GET | `/clients/account-users` | Filter auth_method=account |
| GET | `/clients/voucher-users` | Filter auth_method=voucher |
| GET | `/clients/{id}` | Detail + devices |
| POST | `/clients` | Create; optional auto-voucher path |
| PUT | `/clients/{id}` | Update |
| PATCH | `/clients/{id}/add-ips` | Add device IPs |
| GET | `/clients/{id}/devices` | Devices |
| DELETE | `/clients/{id}` | Delete |
| POST | `/clients/bulk-edit` | Bulk status/auth |

**Risk:** `create_client` does `Client(**client_data.model_dump())` including `additional_ips` / `quota_gb` which are **not** Client columns — likely **broken** for that API path. Auto-created voucher omits required `client_name` — likely **broken**.

### 7.6 Not mounted (schemas exist only) — **planned**

Settings / Reports / Dashboard / AI request schemas in `schemas/schemas.py` have **no routers**.

---

## 8. Existing authentication

| Aspect | Location | Status |
|--------|----------|--------|
| Password hash/verify | `core/security.py` (bcrypt) | **implemented** |
| JWT create/decode | `core/security.py` (`python-jose`, HS256) | **implemented** |
| Token dependency | `core/deps.py` `get_current_user` | **implemented** |
| Login / me / change-password | `api/v1/routers/auth.py` | **implemented** |
| Frontend token attach + 401 redirect | `frontend/src/api/client.ts` | **implemented** |
| Default admin seed | `db/init_db.py` | **implemented** (`admin` / `admin123` by default) |
| Force change password UX | Login does not gate on `must_change_password` | **partially implemented** (flag stored, not enforced in UI) |
| Roles | `admin_users.role` string; no fine-grained RBAC | **minimal / implemented as single-admin** |

Token default TTL: `ACCESS_TOKEN_EXPIRE_MINUTES=1440` (24h).

CORS allows localhost:5173 / 3000 / 127.0.0.1:5173 with credentials.

---

## 9. Existing voucher functionality

**Status:** **implemented** (primary product feature).

| Capability | Where |
|------------|-------|
| Model + JSON MAC helpers | `models/voucher.py` |
| CRUD + stats + detail + recalc | `crud/vouchers.py` |
| HTTP API | `api/v1/routers/vouchers.py` |
| UI | `pages/VoucherManagement.tsx` |
| Schemas | `schemas/schemas.py` (`VoucherCreate/Update/Response/Detail`) |
| Bulk import path | `import_service._import_vouchers` (backend supports; UI has no voucher dropzone) |

**Create rules (API):** unique code; `quota_gb > 0`; `amount ≥ 0`; ≥1 MAC.

**Status rules (code):**

| Usage % | Status |
|--------:|--------|
| < 80 | `active` |
| 80–99 | `nearly_full` |
| exactly 100 | `full` |
| > 100 | `exceeded` |

**Usage storage:** Denormalized on voucher row (`used_gb`, etc.), refreshed on create/update/detail/recalculate-all and after traffic import.

**Optional FK:** `assigned_client_id` exists but voucher UI usage path does **not** require or display client assignment; usage is MAC-driven.

---

## 10. Existing traffic import functionality

**Status:** **implemented**.

### 10.1 Entry

- UI: `Uploads.tsx` → `POST /uploads?file_type=clients|traffic`
- API also accepts `file_type=vouchers` / auto-detect via `detect_file_type`

### 10.2 File reading

- CSV: `pd.read_csv(..., encoding=utf-8, on_bad_lines=skip)`
- Excel: `pd.read_excel(..., engine=openpyxl)`
- Column normalization via alias maps (`CLIENT_COLUMN_MAP`, `TRAFFIC_COLUMN_MAP`, `VOUCHER_COLUMN_MAP`)

### 10.3 Traffic-specific processing (`_import_traffic`)

1. Normalize columns  
2. Parse `traffic_mb` (supports GB/MB/KB/bytes suffixes → MB)  
3. Parse online/offline datetimes (multiple formats)  
4. `process_traffic_matching(...)`  
5. Update `upload_history` counters  
6. `recalculate_all_vouchers(db)`  
7. Delete temp file  

### 10.4 Client import (`_import_clients`)

Upsert-by-username (lowercased). Updates existing; counts updates as `duplicate_rows`. Does **not** recalculate vouchers (PROJECT.md wording is slightly overstated).

### 10.5 Sample / expected columns (from UI + `testData/`)

Traffic (e.g. `testData/1stJune.xlsx`): `IP`, `Client MAC`, `Name`, `Connected Device`, `SSID`, `AP Alias`, `Total(MB)`, `Online Time`, `Offline Time`, `Duration`, …

Clients (e.g. `testData/Clients.xlsx`): `Status`, `Accounts`, `IP`, `MAC`, `Auth Method`, …

### 10.6 Progress tracking

In-memory only — lost on process restart; unsafe for multi-worker uvicorn.

---

## 11. Existing MAC/device logic

### 11.1 Device model — **implemented**

`models/device.py` + `crud/devices.find_or_create_device` — created during matched traffic import when `client_id` and MAC exist.

### 11.2 Matching priority (`traffic_matcher.match_traffic_record`) — **implemented**

1. MAC (lower+strip only — **no** `:` `-` `.` stripping)  
2. IP (strip)  
3. Username (lower+strip)  

Indexes built from `clients` and, for MAC/IP not already present, from `devices`.

### 11.3 Format inconsistency — **broken for MAC path**

Observed data:

- Client MACs often Cisco-dotted: `3668.bfb4.9a6b`
- Traffic MACs often colon-separated: `3E:5E:64:3B:AD:2D`

Exact-format MAC join against clients: **0** matches in sampled analysis; normalized would match many. Successful `client_id` matches in the live DB are largely explained by **IP/username** fallback and/or device indexes already using colon format — **not** client primary MAC dotted form.

### 11.4 Voucher MAC handling — **implemented** (separate path)

- Frontend `normalizeMac` in `VoucherManagement.tsx` (for form validation/display)
- Backend usage service `normalize_mac_address` strips `:`, `-`, `.` and lowercases
- SQL filter mirrors that normalization when summing traffic

**Conclusion:** Voucher usage can succeed even when traffic↔client MAC matching fails.

### 11.5 Manual match API — **implemented**, UI **not implemented**

`POST /traffic/unmatched/{id}/match` sets `client_id` only; does **not** create device or recalc vouchers.

---

## 12. Existing usage calculation

**Status:** **implemented**. Canonical math lives in:

- `backend/app/services/usage_calculation_service.py`
- Applied by `crud/vouchers.recalculate_voucher_usage` / `recalculate_all_vouchers`
- Status derivation in `models/voucher.Voucher.recalculate`

### Formula (as implemented)

```
For each unique normalized MAC on the voucher:
  used_mb += SUM(traffic_logs.traffic_mb)
            WHERE normalize(mac_address) == normalized_mac
              AND (online_time >= start_date 00:00:00 if start_date set)

used_gb      = round(used_mb / 1024, 2)
remaining_gb = round(quota_gb - used_gb, 2)
usage_%      = round((used_gb / quota_gb) * 100, 1)   # 0 if quota==0
status       = f(usage_%)
```

If voucher has **no MACs** but has `client_id` argument path: falls back to summing by `client_id` — current voucher recalc passes MAC list and does **not** use `assigned_client_id` for the sum (`recalculate_voucher_usage` omits client_id). Fallback is effectively unused for normal vouchers.

Traffic Log MAC analytics (`crud/traffic.get_traffic_analytics` with `mac_address`) uses the **same** normalization approach as usage service.

Config thresholds `QUOTA_WARNING/CRITICAL/DANGER` exist in settings but are **unused**; voucher status uses hardcoded 80/100 rules.

---

## 13. Existing tests

| Test | File | Status |
|------|------|--------|
| MAC normalize unit test | `backend/tests/test_usage_calculation_service.py` | **implemented** (2 asserts) |

**Missing:** import pipeline tests, matcher format tests, voucher recalc integration tests, API auth tests, frontend tests. No CI config found in-repo for these.

---

## 14. Existing known limitations

1. **MAC format mismatch** between client imports and traffic imports breaks MAC-priority matching.  
2. **In-memory import task store** — progress lost on restart; not multi-process safe.  
3. **Voucher XLSX export** is CSV content with xlsx naming/MIME inconsistency.  
4. **No Alembic migration pipeline** — only opportunistic SQLite ALTERs for three voucher columns.  
5. **Schema drift** possible (`expiry_date` etc. on disk).  
6. **`must_change_password` not enforced in UI.**  
7. **Client create API** likely broken for `additional_ips`/`quota_gb` dump into ORM; auto-voucher missing `client_name`.  
8. **Voucher bulk import** exists in backend but has **no Upload UI zone**.  
9. **Unmatched traffic UI** cannot trigger manual match endpoint.  
10. **Manual match** does not recalc vouchers / attach devices.  
11. **Client import** does not trigger voucher recalculation.  
12. **Upload/download split unused** — `VoucherMACUsage.upload_mb/download_mb` always 0.  
13. **Default SECRET_KEY** unsafe for production if unchanged.  
14. **SQLite single-file** limits concurrent write throughput for large imports.  
15. **Removed feature residue** (OpenRouter, reportlab, settings schemas, dashboard types) increases confusion.

---

## 15. Technical debt

- Duplicate `Settings` definition in `backend/app/core/__init__.py` vs `config.py`.  
- Dead schemas (Dashboard/AI/Reports/Settings) and unused deps (`httpx` for OpenRouter, `reportlab`, `aiofiles`, `alembic`, frontend `recharts`).  
- `settings` table without API.  
- Clients API maintained without Clients page (orphaned but still useful for matching).  
- `IMPORT_CHUNK_SIZE` / quota threshold settings unused.  
- `Client.create` commented-out earlier implementation left adjacent to live code.  
- PROJECT.md claims client imports trigger voucher recalc — **code does not**.  
- Passlib listed in requirements but hashing uses bcrypt directly.  
- Large VoucherManagement.tsx monolith (1k+ lines).  
- Types file retains removed-product interfaces.

---

## 16. Important dependencies

### Backend (`backend/requirements.txt`)

| Package | Used for | Active? |
|---------|----------|---------|
| fastapi, uvicorn, python-multipart | API / uploads | **yes** |
| sqlalchemy | ORM | **yes** |
| alembic | migrations | **listed, not wired** |
| pydantic, pydantic-settings | validation/config | **yes** |
| python-jose, passlib, bcrypt | auth | jose+bcrypt **yes**; passlib peripheral |
| pandas, openpyxl | import | **yes** |
| httpx | OpenRouter | **unused in app code** |
| reportlab | PDF reports | **unused** |
| aiofiles | async files | **unused** |

### Frontend (`frontend/package.json`)

| Package | Active? |
|---------|---------|
| react 19, react-dom, react-router-dom | **yes** |
| axios | **yes** |
| lucide-react | **yes** |
| react-dropzone | **yes** |
| recharts | **installed, no active page dependency needed for V1.00 core** |
| vite 8, tailwindcss 4, typescript | **yes** |

---

## 17. Environment / configuration requirements

### Env file: `backend/.env` (see `.env.example`)

| Variable | Default / notes |
|----------|-----------------|
| `DATABASE_URL` | `sqlite:///./data/network_manager.db` |
| `SECRET_KEY` | placeholder — change for production |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` |
| `OPENROUTER_API_KEY` | unused |
| `DEFAULT_AI_MODEL` | unused |
| `HOST` / `PORT` | `0.0.0.0` / `8000` |
| `DEFAULT_ADMIN_USERNAME` / `PASSWORD` | `admin` / `admin123` |

Also code defaults: `QUOTA_*_THRESHOLD`, `IMPORT_CHUNK_SIZE`, path dirs under `backend/` (`data`, `uploads`, `data/backups`, `data/reports`) auto-created.

### Runtime

```bash
./start.sh
# Frontend http://localhost:5173
# Backend  http://localhost:8000
# OpenAPI  http://localhost:8000/docs
```

Vite proxies `/api` → `http://localhost:8000`.

Python 3 + Node/npm required. Backend prefers `backend/venv` per `start.sh`.

---

## 18. V1.00 features that MUST NOT be broken

1. **JWT login + bearer-protected APIs** (`/auth/login`, interceptor, `get_current_user`).  
2. **Three-page product routes** and layout navigation (Uploads / Traffic / Vouchers).  
3. **File upload → background import → status polling → history**.  
4. **Traffic fingerprint deduplication** semantics.  
5. **Traffic column alias mapping** for existing Ruijie-shaped exports (`Client MAC`, `Total(MB)`, `Online Time`, `AP Alias`, etc.).  
6. **Client list import upsert-by-username**.  
7. **Automatic `recalculate_all_vouchers` after successful traffic import**.  
8. **Manual Recalculate All** on voucher page / API.  
9. **MAC-normalized usage summation** and `used_gb = mb/1024` rounding behavior.  
10. **Voucher status thresholds** (80 / 100 / >100).  
11. **Voucher CRUD validations** (quota > 0, ≥1 MAC, unique code).  
12. **Traffic Logs search, unmatched tab, summary cards, MAC total analytics**.  
13. **Voucher search/filter/sort/stats/export/detail per-MAC table**.  
14. **SQLite WAL + startup `init_db` seeding/migration path** for existing deployments.  
15. **Vite `/api` proxy contract**.  
16. **Health endpoint `GET /api/health`**.

---

## 19. Recommended extension points

Safe places to extend without a full rewrite:

| Extension | Prefer touching |
|-----------|-----------------|
| Improve MAC matching | `traffic_matcher.py` (+ shared normalize helper already in `usage_calculation_service.py`) |
| New import source / Ruijie API | New service alongside `import_service.py`; keep CSV path intact |
| Persistent job queue | Replace `import_task_store` + BackgroundTasks behind same `/uploads` API contract |
| Schema evolution | Introduce real Alembic; stop relying only on ad-hoc ALTER |
| Clients UI revival | Existing `/clients` API + types; add page only |
| Voucher ↔ controller enforcement | New layer; do **not** change usage formula casually |
| Auth hardening | Enforce `must_change_password`; rotate `SECRET_KEY` |
| Tests | Expand around `usage_calculation_service`, matcher normalize, import fingerprints |
| Cleanup | Remove or quarantine dead OpenRouter/report/settings surface |

Avoid casually changing:

- Fingerprint composition  
- Voucher status bands  
- `used_gb` rounding / GB divisor  
- Online-time ≥ start_date inclusion rule without a migration/comms plan  

---

## 20. Unknowns requiring further investigation

1. **Whether deployed environments rely on IP/username matching more than MAC** given dotted client MACs.  
2. **Authoritative meaning of legacy `expiry_date`** in older DBs (unused by current model).  
3. **Whether any external operator scripts call Clients / analytics / match APIs** not used by the SPA.  
4. **Intended true XLSX export** vs intentional Excel-compatible CSV.  
5. **Why `core/__init__.py` duplicates Settings** — accidental copy or unused package entrypoint.  
6. **Production SECRET_KEY / admin password rotation state**.  
7. **Multi-instance / reverse-proxy deployment assumptions** (none documented beyond localhost).  
8. **Exact Ruijie controller versions / export formats** beyond current `testData/` samples.  
9. **Whether voucher MACs are always operator-entered colon format** in production (observed yes in local DB).  
10. **Performance ceiling** of full-table voucher recalc after large imports (N vouchers × M MACs × SQL sums).  
11. **Safety of concurrent overlapping imports** into the same SQLite file.  
12. **Scope of “V1.5” product requirements** not present in this repo yet (out of V1.00 audit scope).

---

## Traffic-processing pipeline (detailed verified flow)

```
[Operator drops CSV/XLSX on Uploads]
        │
        ▼
POST /api/v1/uploads?file_type=traffic|clients
        │  save temp file under UPLOAD_DIR
        ▼
BackgroundTasks → import_service.import_file()
        │  read with pandas
        │  detect or honor file_type hint
        │  create upload_history (status=processing)
        │
        ├─ traffic ──► normalize TRAFFIC_COLUMN_MAP
        │              parse traffic_mb + datetimes
        │              process_traffic_matching():
        │                fingerprint = sha256(mac|ip|online|offline|duration)
        │                skip in-batch / DB fingerprint duplicates
        │                match client: MAC → IP → username
        │                find_or_create_device if matched+mac
        │                insert traffic_logs (client_id may be NULL)
        │              recalculate_all_vouchers()
        │
        ├─ clients ──► upsert Client by username
        │              (no voucher recalc)
        │
        └─ vouchers ► insert new codes; set_mac_addresses; recalculate() on zero/initial used
                       (no Upload UI for this path)
        │
        ▼
upload_history status=completed; temp file deleted
UI polls /uploads/status/{task_id}; toast; history refresh

[Voucher used/remaining]
        │
        ▼
For each voucher MAC (unique normalized):
  SUM traffic_logs.traffic_mb where mac normalizes equal
  AND online_time >= start_date (if set)
→ used_gb, remaining, %, status
```

**Important separation:** Client matching updates `traffic_logs.client_id` for browse/unmatched stats. **Voucher quota math does not require a matched client** — only matching MACs on traffic rows.

---

### V1.5 Extension Risk Register

Anything that could be accidentally broken when implementing V1.5:

| ID | Risk | Why fragile | Mitigation for V1.5 agents |
|----|------|-------------|----------------------------|
| R1 | Change MAC normalization inconsistently | Usage SQL, traffic analytics, and matcher already diverge | One shared normalize helper; update matcher + usage + analytics together + tests |
| R2 | Alter fingerprint inputs | Silent re-import of “duplicates” or loss of dedup | Keep fingerprint formula stable or migrate fingerprints |
| R3 | Change `used_gb = mb/1024` rounding | Live vouchers already store rounded values / statuses | Document conversion; backfill if formula changes |
| R4 | Change status thresholds | UI badges/filters/colors hardcode same bands | Keep 80/100 semantics or migrate statuses intentionally |
| R5 | Replace BackgroundTasks without preserving API | Uploads UI polls task_id contract | Keep `/uploads` + `/status` response shape |
| R6 | Drop Clients APIs or client import | Matching quality + existing data depend on them | Treat clients/devices as still first-class even without UI |
| R7 | Rewrite voucher MAC storage format | JSON-in-TEXT + ilike search | Migrate carefully; keep `get/set_mac_addresses` |
| R8 | Aggressive schema wipe / recreate | Production SQLite has legacy columns + real traffic | Prefer additive Alembic; never wipe without backup |
| R9 | Multi-worker uvicorn without shared task store | Progress/status broken | Sticky sessions or Redis/DB task store |
| R10 | “Fix” dotted MAC only in one layer | Matching vs usage diverge further | Normalize at ingest for traffic_logs and clients |
| R11 | Reintroduce removed pages by restoring old type guesses | Dead schemas ≠ working features | Reimplement against this baseline, don’t assume old pages exist |
| R12 | Touch CORS / proxy / auth header shapes | SPA breaks login/API | Preserve Bearer + `/api` proxy |
| R13 | Recalc only some vouchers after import | Quotas go stale | Keep post-traffic full recalc or explicit incremental with proven correctness |
| R14 | Use `assigned_client_id` as primary usage key | Current usage ignores it | Don’t switch calculation basis without explicit product decision |
| R15 | Export format changes without warning | Operators expect current CSV download | Version export or keep CSV default |
| R16 | Ignore Ruijie-shaped column aliases | Today’s `testData` imports stop working | Preserve `TRAFFIC_COLUMN_MAP` aliases |
| R17 | Concurrent large imports on SQLite | Locking / partial commits | Queue imports; document single-writer |
| R18 | Quietly remove `recalculate-all` | Operators rely on manual fix button | Keep endpoint + UI action |
| R19 | Seed/overwrite default admin in prod | Lockout or reset passwords | Seed only when missing (current behavior) |
| R20 | Assume Ruijie integration exists | No code exists — false dependency | Build as net-new; exports-only today |

---

**End of V1.00 baseline.** Downstream V1.5 agents should treat this file as the source of truth for “what already works” unless a later audit amends it.
