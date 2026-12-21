# Ordering Data Management System — Backend

FastAPI + SQLAlchemy + PostgreSQL backend for the Ordering module. Schema and design
rationale are in the "Ordering Schema Manifest" reviewed earlier in this project.

## Setup

1. **Create a PostgreSQL database.**
   ```sql
   CREATE DATABASE ordering_db;
   ```

2. **Create a virtual environment and install dependencies.**
   ```
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```
   (Already done in this checkout — the `venv/` folder here is ready to use.)

3. **Configure environment variables.** Copy `.env.example` to `.env` and fill in:
   - `DATABASE_URL` — your Postgres connection string
   - `JWT_SECRET_KEY` — any long random string
   - `CARD_ENCRYPTION_KEY` — generate with:
     ```
     python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
     ```
   - `FIRST_ADMIN_EMAIL` / `FIRST_ADMIN_PASSWORD` — your first login

4. **Create tables and seed master data.**
   ```
   python -m scripts.init_db
   python -m scripts.seed
   ```
   `seed.py` creates the platforms/brands/customer types/payment methods/order statuses
   already confirmed in the schema manifest (the same defaults pre-filled on the printable
   worksheets), plus your first Admin user. Safe to re-run.

5. **Run the server.**
   ```
   uvicorn app.main:app --reload --host 0.0.0.0
   ```
   API docs at `http://localhost:8000/docs`. `--host 0.0.0.0` makes it reachable from
   other devices on the LAN too, not just this machine.

## Running tests

```
pip install -r requirements-dev.txt
pytest
```

## Production deployment

From the repo root:

```
cp .env.prod.example .env.prod      # fill in every value (secrets generation commands inside)
docker compose --env-file .env.prod up -d --build
```

- `ENVIRONMENT=production` makes the app **refuse to start** with placeholder secrets, a
  JWT secret under 32 chars, SQLite, or an empty/`*` `ALLOWED_ORIGINS`.
- API docs are off in production (`ENABLE_DOCS=true` to override).
- Probes: `GET /api/health` (liveness), `GET /api/ready` (checks the database).
- Every response carries `X-Request-ID`; logs go to stdout with that id; unhandled errors
  return `{"detail": "Internal server error", "request_id": ...}` and log the traceback.
- Terminate TLS in front of nginx (load balancer / Caddy / certbot) - HSTS is already sent.
- Run **one** backend process: the login rate limiter is in-process (see `auth/rate_limit.py`).
- Back up the `pgdata` volume **and** keep `CARD_ENCRYPTION_KEY` safe: losing the key makes
  stored card numbers unrecoverable.
- Rotate the seeded first-admin password after first login.

## Migrations (Alembic)

Scaffolding is in `alembic/`. The existing database was built with `create_all`, so
baseline it once, then use migrations for every schema change:

```
alembic revision --autogenerate -m "baseline"   # review the generated file
alembic stamp head                              # on the existing database only
alembic revision --autogenerate -m "describe change"
alembic upgrade head
```

After that, switch the Dockerfile's `init_db` step to `alembic upgrade head`.

## Notes

- `scripts.init_db` uses `create_all()`, which never alters existing tables - use Alembic
  (above) for schema changes.
- **Payment cards**: full numbers are encrypted at rest (Fernet, key from
  `CARD_ENCRYPTION_KEY`) and only ever decrypted through the audited
  `POST /api/payment-cards/{id}/reveal` endpoint (Admin-only, every call logged to
  `card_access_log`). CVV/expiry are never stored, by design — not configurable.
- **Excel import** is two-step by design: `POST /api/orders/import/preview` validates and
  returns counts/errors without writing anything, `POST /api/orders/import/confirm` (with
  the returned `import_token`) does the actual insert. Same shape for
  `/api/orders/status-import/*`.
