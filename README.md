# Ordering Data Management System

## Run everything

```
npm run dev
```

Starts the backend (`http://127.0.0.1:8000`, docs at `/docs`) and frontend (Vite prints
its actual port — 5173 unless something else is using it) together, with `[backend]` /
`[frontend]` prefixed log output. Ctrl+C stops both.

First-time setup for each side is still separate — see `backend/README.md` and
`frontend/README.md` (PostgreSQL setup, `.env` files, `npm install`, seeding master data).
`npm run dev` only starts already-configured servers; it doesn't run setup steps.

## Structure

- `backend/` — FastAPI + PostgreSQL API
- `frontend/` — React + Vite dashboard
- `master-data-worksheets/` — printable worksheets used to collect master data by hand
- `dev.js` — the two-process runner behind `npm run dev`
