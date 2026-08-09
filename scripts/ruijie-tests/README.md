# Ruijie lab tests (isolated)

These scripts verify Ruijie Cloud Open API behavior for NetManager V1.5.

They are **not** imported by the production FastAPI/React app.

## Setup

```bash
cd scripts/ruijie-tests
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# edit .env — never commit it
```

Required for API calls:

- `RUIJIE_APPID`
- `RUIJIE_SECRET`
- `RUIJIE_CLOUD_URL` (default Asia)
- `RUIJIE_GROUP_ID`
- For create tests: `RUIJIE_USER_GROUP_ID`, `RUIJIE_PROFILE_ID`
- Mutations off by default (`RUIJIE_ALLOW_MUTATIONS=0`)

## Run

```bash
python run_all.py
```

Sanitized JSON lands in `results/`. Use that to refresh `docs/v1.5/RUIJIE_VERIFICATION.md`.

## Safety

- Prefer `nmtest` prefixed accounts/vouchers
- Do not enable `RUIJIE_ALLOW_DELETE` against production tenants
- Secrets must never appear in docs, commits, or screenshots
