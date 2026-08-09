# NetManager

Network voucher and traffic management system.

## Quick start

```bash
chmod +x start.sh
./start.sh
```

Open **http://localhost:5173** — login with `admin` / `admin123`.

| Service | URL |
|---------|-----|
| Frontend | http://localhost:5173 |
| Backend | http://localhost:8000 |
| API docs | http://localhost:8000/docs |

## What it does

Three main pages:

- **Uploads** — import client lists and traffic logs (CSV / XLSX)
- **Traffic Logs** — browse and search network traffic
- **Voucher Management** — create vouchers, attach MACs, track quota usage

Voucher usage recalculates automatically after traffic uploads.

## Full documentation

See **[PROJECT.md](./PROJECT.md)** for architecture, data model, API overview, and how usage calculation works.
