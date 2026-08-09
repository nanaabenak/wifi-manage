# NetManager — Project Description

NetManager is a full-stack **network voucher and traffic management** application. Operators upload client lists and traffic logs, create internet vouchers tied to MAC addresses, and automatically track data usage against purchased quotas.

The product surface is intentionally focused on three workflows:

1. **Uploads** — import client lists and traffic logs  
2. **Traffic Logs** — browse, search, and summarize network traffic  
3. **Voucher Management** — create and monitor customer bandwidth vouchers  

---

## What the system does

Internet vouchers represent a client’s purchased data quota. Each voucher has:

- A unique voucher code  
- Client name and purchase amount  
- Quota in GB  
- One or more MAC addresses  
- An optional start date  

Whenever traffic logs are uploaded, the system recalculates usage for every voucher by summing traffic for its MAC addresses **on or after** the voucher start date. Status, remaining quota, and dashboard stats update from that calculation.

---

## Tech stack

| Layer | Technology |
|-------|------------|
| Backend | FastAPI, SQLAlchemy 2, SQLite (WAL mode) |
| Frontend | React 19, TypeScript, Vite 8, Tailwind CSS v4 |
| Auth | JWT (`python-jose`) + bcrypt |
| File import | Pandas, openpyxl (CSV / XLSX) |
| HTTP client (frontend) | Axios |
| Icons | Lucide React |

---

## Repository layout

```
wifi-manage/
├── backend/
│   ├── app/
│   │   ├── api/v1/routers/     # REST API routes
│   │   ├── core/               # Config, JWT security, deps
│   │   ├── crud/               # Database operations
│   │   ├── db/                 # Engine, session, init + migrations
│   │   ├── models/             # SQLAlchemy models
│   │   ├── schemas/            # Pydantic request/response models
│   │   ├── services/           # Import, matching, usage calculation
│   │   └── main.py             # FastAPI entrypoint
│   ├── data/                   # SQLite database file
│   ├── uploads/                # Uploaded import files
│   ├── tests/
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── api/                # Axios API client
│       ├── components/layout/  # Sidebar, Header, Layout shell
│       ├── context/            # Auth, Theme, Toast
│       ├── pages/              # Login, Uploads, Traffic, Vouchers
│       ├── types/
│       ├── utils/
│       ├── App.tsx
│       └── index.css           # Theme + layout spacing system
├── testData/                   # Sample Excel traffic / client files
├── start.sh                    # Starts backend + frontend
└── README.md
```

---

## Application pages

### Login (`/login`)

JWT-based admin login. Default credentials (seeded on first run):

- Username: `admin`  
- Password: `admin123`  

### Uploads (`/uploads`)

Two drag-and-drop zones:

| Zone | Purpose |
|------|---------|
| Client list | Import accounts / voucher users (username, MAC, IP, auth method, etc.) |
| Traffic log | Import session traffic (MAC, IP, online time, total MB, AP, SSID, …) |

Imports run as background tasks with progress polling. After a **traffic** import completes, all voucher usages are recalculated automatically.

### Traffic Logs (`/traffic`)

- Summary cards: total records, total traffic, matched / unmatched counts  
- Tabs: all logs vs unmatched  
- Search by username, MAC, IP, SSID, AP  
- Date range filters  
- When the search looks like a MAC address, shows total traffic for that MAC  

Usage totals use the same MAC-normalization logic as vouchers.

### Voucher Management (`/vouchers`)

Full voucher admin UI:

- Summary stats (total, active, nearly full, exceeded, used, remaining, revenue)  
- Search by voucher code, client name, or MAC  
- Filters: status, date presets / custom range  
- Sorting: client, code, start date, newest/oldest, usage, remaining, quota  
- Card grid with usage progress bars and status badges  
- Create / edit modal with dynamic MAC address fields  
- Details drawer with per-MAC usage table  
- Delete confirmation  
- Export (CSV / Excel-compatible)  
- Manual **Recalculate** action  

#### Voucher status rules

| Usage | Status |
|-------|--------|
| 0–79% | Active (green) |
| 80–99% | Nearly Full (yellow) |
| Exactly 100% | Full (orange) |
| Above 100% | Quota Exceeded (red) |

#### Usage formula

```
Voucher used GB = sum(traffic_mb for each unique MAC) / 1024
                  only where online_time >= voucher.start_date

Remaining = Quota − Used
Usage %   = (Used ÷ Quota) × 100
```

---

## Backend API

Base URL: `http://localhost:8000/api/v1`  
Interactive docs: `http://localhost:8000/docs`

| Prefix | Role |
|--------|------|
| `/auth` | Login, me, change password |
| `/uploads` | Upload files, poll status, history |
| `/traffic` | List logs, unmatched, analytics |
| `/vouchers` | CRUD, stats, export, recalculate-all |
| `/clients` | Client/device APIs used by import matching (no dedicated UI page) |
| `/api/health` | Health check |

### Notable voucher endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/vouchers` | Paginated list + filters |
| `GET` | `/vouchers/stats` | Dashboard statistics |
| `GET` | `/vouchers/export` | CSV export |
| `GET` | `/vouchers/{id}` | Detail + per-MAC usage |
| `POST` | `/vouchers` | Create |
| `PUT` | `/vouchers/{id}` | Update |
| `DELETE` | `/vouchers/{id}` | Delete |
| `POST` | `/vouchers/recalculate-all` | Recompute all usages |

---

## Data model (core tables)

| Table | Purpose |
|-------|---------|
| `admin_users` | Login accounts |
| `clients` | Imported network clients (for matching) |
| `devices` | Devices / MACs linked to clients |
| `traffic_logs` | Individual traffic sessions (`traffic_mb`, MAC, times, …) |
| `vouchers` | Customer vouchers + stored usage fields |
| `upload_history` | Import batch metadata |
| `settings` | Legacy settings table (still present; settings UI removed) |

### Voucher fields

- `voucher_code` (unique)  
- `client_name`  
- `amount`  
- `quota_gb`, `used_gb`, `remaining_gb`, `usage_percentage`  
- `start_date`  
- `mac_addresses` (JSON array stored as text)  
- `status` (`active` \| `nearly_full` \| `full` \| `exceeded`)  
- `notes`  
- `assigned_client_id` (optional FK)  
- `created_at`, `updated_at`  

On startup, `init_db()` creates missing tables and **migrates** older voucher schemas by adding `client_name`, `amount`, and `mac_addresses` if needed (SQLite `ALTER TABLE`).

---

## Key backend services

### `import_service.py`

Parses CSV/XLSX with flexible column-name mapping, writes clients or traffic rows, updates upload history, and triggers voucher recalculation after client/traffic imports.

### `traffic_matcher.py`

Matches traffic rows to clients by MAC → IP → username. Creates/links devices. Deduplicates via fingerprint.

### `usage_calculation_service.py`

Shared usage math used by vouchers (and aligned with Traffic Log MAC analytics):

- Normalizes MACs (strips `:`, `-`, `.`, lowercases)  
- Sums `traffic_logs.traffic_mb` for a MAC  
- Optionally filters by `start_date`  
- Sums unique MACs for a voucher  

---

## Frontend architecture

- **React Router** — `/login`, `/uploads`, `/traffic`, `/vouchers`  
- **Layout shell** — sticky sidebar + main content (flex layout; content never sits under the nav)  
- **AuthContext** — JWT in storage, protected routes  
- **ToastContext** — success / error / info notifications  
- **Spacing system** — explicit layout CSS in `index.css` (page gaps, card padding, grids) so spacing is reliable  

Active pages only:

- `Login.tsx`  
- `Uploads.tsx`  
- `TrafficLogs.tsx`  
- `VoucherManagement.tsx`  

Removed from the product (no UI / routers): Dashboard, Clients page, Traffic Analytics page, Reports, Settings, Backup/Restore, AI Assistant.

---

## How traffic → vouchers stay in sync

```
Upload traffic XLSX/CSV
        ↓
import_service stores traffic_logs
        ↓
recalculate_all_vouchers()
        ↓
For each voucher:
  sum MAC usage since start_date
  update used_gb / remaining / % / status
        ↓
UI stats, cards, and progress bars reflect new usage
```

No manual refresh is required after a successful traffic import (toasts confirm processing and usage update). Operators can also click **Recalculate** on the voucher page.

---

## Running the project

```bash
chmod +x start.sh
./start.sh
```

| Service | URL |
|---------|-----|
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:8000 |
| OpenAPI docs | http://localhost:8000/docs |

Default login: `admin` / `admin123`

### Manual start (optional)

```bash
# Backend
cd backend
source venv/bin/activate   # or ./venv/bin/uvicorn …
uvicorn app.main:app --reload --port 8000

# Frontend
cd frontend
npm install
npm run dev
```

Vite proxies `/api` → `http://localhost:8000`.

---

## Configuration

Backend env (see `backend/.env.example`):

- `SECRET_KEY` — JWT signing  
- `DEFAULT_ADMIN_USERNAME` / `DEFAULT_ADMIN_PASSWORD` — seeded admin  
- Database path defaults under `backend/data/`  

---

## Sample data

`testData/` contains example Excel files (daily traffic exports and a clients workbook) useful for exercising import + voucher usage recalculation.

---

## Design principles of the current codebase

1. **Three primary pages only** — uploads, traffic, vouchers  
2. **One usage algorithm** — Traffic analytics and vouchers share MAC normalization / summation logic  
3. **Vouchers own their MACs** — usage is MAC-based from `start_date`, not a separate calculator on the frontend  
4. **SQLite-friendly migrations** — startup adds missing voucher columns instead of requiring a full DB wipe  
5. **Import matching still uses clients/devices** — even without a Clients UI, client uploads improve traffic matching  

---

## Summary

NetManager turns raw network export files into an operational view of customer bandwidth vouchers. Upload traffic, attach MACs to vouchers, and the app keeps quota usage, remaining data, and status badges up to date automatically.
