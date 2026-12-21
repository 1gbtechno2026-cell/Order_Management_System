# Ordering Data Management System — Frontend

React + Vite dashboard for the Ordering module. Talks to the FastAPI backend in `../backend`.

## Setup

```
npm install
cp .env.example .env   # VITE_API_URL is optional - only set it if the API isn't on the same host as the page
npm run dev
```

Vite prints the actual URL it's serving on (it moves to the next free port if 5173 is
taken) — open that in a browser and sign in with a user created via the backend's
`scripts/seed.py` or the Users screen.

## Structure

```
src/
  components/   shared UI: DataTable, Modal, FormModal, MasterDataPage (generic CRUD screen), ...
  pages/        one file per route; pages/master/ holds the master-data screens
  layouts/      AppLayout (sidebar + content)
  services/     API client (services/api.js) and one module per resource
  context/      AuthContext (current user, login/logout, token)
  hooks/        useAuth, useDebounce
  utils/        formatters, role constants
```

Most master-data pages (`Platforms`, `Brands`, `Customer Types`, ...) are just a config
object passed to `components/MasterDataPage.jsx` — see `pages/master/PlatformsPage.jsx`
for the simplest example. Payment Cards and Users have their own page files since they
need extra behavior (encrypted-card reveal, password fields) the generic component
doesn't cover.

## Notes

- Role-based UI (`utils/roles.js`) mirrors the backend's role checks — it hides buttons a
  user can't use, but the backend is the actual enforcement point.
- Product filters (Brand → Model → Variant, both on the Orders page and in the Add/Edit
  form) fetch the full active list once and filter client-side, rather than adding
  server-side FK-filter query params — simplest option while catalog sizes stay in the
  hundreds, not the case if it grows into the thousands.
