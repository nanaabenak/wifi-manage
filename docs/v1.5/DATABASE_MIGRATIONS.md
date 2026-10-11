# Database migrations — local PostgreSQL & Supabase

NetManager V1.5 uses **Alembic** for schema changes. The same revision files work for:

- Docker Compose PostgreSQL (dev)
- Supabase PostgreSQL (staging/production)
- SQLite (dev fallback via `init_db()` `create_all` — not a substitute for Alembic in cloud)

Application code talks to Postgres through SQLAlchemy URLs only. **No Supabase Auth / Data API / RLS-specific business logic** is required for core models.

## Prerequisites

```bash
cd backend
python -m venv venv && source venv/bin/activate   # if needed
pip install -r requirements.txt                   # includes alembic, psycopg
```

## Local PostgreSQL

```bash
# from repo root — host port 5433 → container 5432
docker compose up -d postgres

# backend/.env (untracked)
DATABASE_URL=postgresql+psycopg://netmanager:netmanager@127.0.0.1:5433/netmanager
```

Apply migrations:

```bash
cd backend
export DATABASE_URL=postgresql+psycopg://netmanager:netmanager@127.0.0.1:5433/netmanager
alembic upgrade head
alembic current
```

Optional tests against Postgres:

```bash
export PYTHONPATH=.
export TEST_DATABASE_URL=postgresql+psycopg://netmanager:netmanager@127.0.0.1:5433/netmanager
pytest -q tests/test_v15_schema.py tests/test_accounting_fifo.py
```

> `TEST_DATABASE_URL` fixtures **DROP SCHEMA public CASCADE** between runs. Never point this at staging/production.

## Supabase PostgreSQL

1. Create a Supabase project; copy the Postgres connection string (prefer **pooler** URI for app runtime, direct for migrations if advised by Supabase).
2. Convert to SQLAlchemy form if needed:

   ```text
   postgresql+psycopg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres
   ```

3. Set `DATABASE_URL` on Render (API + worker) and optionally `DB_SSL_REQUIRE=true`.
4. Run as a release/one-off job **before** serving traffic:

   ```bash
   cd backend
   alembic upgrade head
   ```

5. Do **not** expose the DB password to Vercel or the browser.

## Existing V1.00 SQLite databases

`init_db()` still calls `Base.metadata.create_all()`, so new V1.5 tables appear on app boot without destroying `traffic_logs` / `vouchers` / `admin_users`.

To track the SQLite file with Alembic after tables already exist:

```bash
cd backend
export DATABASE_URL=sqlite:///./data/network_manager.db
# Only when schema already matches models:
alembic stamp head
```

Fresh SQLite: prefer `alembic upgrade head` **or** boot once (`create_all`) then `stamp head`.

## Revision inventory

| Revision | Purpose |
| --- | --- |
| `7a2ab4aff0a5` | Baseline V1.00 tables + full V1.5 schema (additive) |
| `b3f1c07d2a45` | `auth_sessions` + `password_reset_tokens` (see [`AUTHENTICATION.md`](./AUTHENTICATION.md)) |
| `c8e4a91b3d70` | Payment state machine statuses + `transaction_reference` (see [`PAYMENT_STATE.md`](./PAYMENT_STATE.md)) |

**Downgrade** of the baseline revision drops those tables — **never** run `alembic downgrade` against production data.

## Data cutover (SQLite → Postgres)

Schema migrations ≠ data migration. Moving V1.00 rows into Postgres remains a separate ops task (`pgloader`, custom ETL, or fresh start). See `INFRASTRUCTURE.md` U5.

## Safety rules

- Never commit `.env` secrets.
- Never drop `traffic_logs` / legacy voucher columns without a backup and an explicit migration.
- Prefer additive Alembic revisions for future changes.
