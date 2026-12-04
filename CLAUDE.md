# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

WebTool3 is a Django-based web application for the DAV (German Alpine Club) section Allgäu Kempten. It manages tours, courses (Kurse), talks (Vorträge), and other events, including guide profiles, qualifications, seasons, and booklet generation. The project language is German; model field names, admin labels, and domain terminology are German.

## Architecture

The project is a **Django REST Framework backend + Angular 21 frontend** (SPA).

```
WebTool3/
├── webtool/               # Django project root (manage.py lives here)
│   ├── config/
│   │   ├── settings/      # base.py, local.py, production.py, travis.py
│   │   └── urls.py
│   ├── server/            # Single Django app with all domain logic
│   │   ├── models/        # One file per domain entity; __init__.py re-exports all
│   │   ├── serializers/
│   │   │   ├── frontend/  # Used by Angular SPA (read-heavy, camelCase JSON)
│   │   │   ├── client/    # Used by external clients/booklet generation
│   │   │   └── auth/      # Login/logout serializers
│   │   ├── views/
│   │   │   ├── frontend/  # ViewSets for Angular SPA
│   │   │   ├── client/    # ViewSets for external client API
│   │   │   └── auth/      # Login/logout views
│   │   ├── filters/       # django-filter FilterSets
│   │   ├── actors/        # Business logic actors (e.g. booklet generation)
│   │   ├── management/commands/  # Custom management commands
│   │   └── migrations/
│   └── frontend/          # Angular 21 SPA (standalone, zoneless, PrimeNG 21)
│       └── src/app/
│           ├── core/      # Stores (@ngrx/signals), services, layout
│           ├── shared/    # Reusable dialogs, styles, util (date, validators)
│           ├── models/    # Wire-format interfaces (tour, instruction, value, …)
│           └── features/  # Lazy-loaded routes
│               ├── dashboard/
│               ├── tours/        # tour-list, tour-detail
│               ├── instructions/ # Courses: instruction-list, instruction-detail
│               ├── youth/        # /youth: Jugend on Tour + youth-flagged sessions/events, youth requirement panel
│               ├── sessions/     # Group dates: session-list, session-detail (also /events: the group EVT)
│               └── guides/       # Trainers — components exist, route still stubbed
├── pyproject.toml         # Python dependencies (managed with uv)
└── docker-compose.yml     # Local dev: PostgreSQL + Django
```

### API structure

- `/api/frontend/*` — Angular SPA endpoints (ViewSets in `server/views/frontend/`)
- `/api/client/*` — External client endpoints (ViewSets in `server/views/client/`)
- `/api/login/`, `/api/logout/` — Session auth

### Key domain models

- **Season** — The current active season (year). All major entities are scoped to a season.
- **Event** — Base for Tour, Instruction (Kurs), Talk (Vortrag). Has a `Reference` as primary key.
- **Guide** — Staff/volunteer profile linked to Django `User`.
- **State** — Workflow states for events (In Arbeit → Fertig → Freigegeben → Veröffentlicht → Durchgeführt).
- **Collective / Session** — Groups (Gruppen) and their sessions.
- **Booklet** — PDF program booklet generation.

## Development Setup

### Docker (recommended)

```bash
docker compose up
```

The `.env` file at the project root is loaded automatically. On first run, initialize the database:

```bash
docker compose exec web python webtool/manage.py migrate
docker compose exec web python webtool/manage.py createcachetable
docker compose exec web python webtool/manage.py init_season
```

### Local without Docker

Set required environment variables (see `.env` for reference values), then from the project root:

```bash
cd webtool
python manage.py runserver
```

Required env vars: `DJANGO_SETTINGS_MODULE`, `DJCODE_SECRET_KEY`, `DJCODE_DB_ENGINE`, `DJCODE_DB_HOST`, `DJCODE_DB_PORT`, `DJCODE_DB_NAME`, `DJCODE_DB_USER`, `DJCODE_DB_PASSWORD`.

### Frontend development

```bash
cd webtool/frontend
npm install
npm start          # ng serve on :4201, proxy to Django on :8000
```

The proxy (`proxy.conf.json`) forwards `/api/login/`, `/api/logout/`, and `/api/frontend/*` to `http://localhost:8000`.

The dev server uses port **4201** (`angular.json`), a leftover from the time the
old Angular 7 app still occupied 4200 — it can be moved back now that the old
frontend is gone.

## Commands

### Django

```bash
# Run from webtool/ directory (or use docker compose exec web ...)
python manage.py migrate
python manage.py createcachetable
python manage.py init_season          # Seed all reference data for a new season
python manage.py publish_events       # Publish approved events
python manage.py update_seasons       # Update season-scoped data
python manage.py replication          # Replicate data to external system
```

### Backend tests

pytest + pytest-django, run inside the `web` container (the host has no Python).
Tests live in `webtool/server/tests/`, shared fixtures in
`webtool/server/tests/conftest.py`. Config sits in `pyproject.toml`
(`[tool.pytest.ini_options]`), settings in `config/settings/test.py`.

```bash
docker compose exec web pytest                 # all tests
docker compose exec web pytest --create-db     # rebuild the test DB after model changes
docker compose exec web pytest --cov=server    # with coverage
```

Things to know about the setup:

- **The image installs exact versions from `uv.lock`**, including the `dev` group
  with pytest — the same Django as production. After changing dependencies, run
  `uv lock` and rebuild: `docker compose build web && docker compose up -d web`.
- **The image carries TeX Live, Ghostscript and poppler**, so the printout, the
  claim ("Abrechnung", `server/claims.py`) and the PDF tests work locally too.
  Locally that is TeX Live 2025, the server runs 2022 with fewer packages: try a
  template with a new package on the server before relying on it. The server has
  Ghostscript (`gs`) but **no poppler**: `server/receipts.py` uses Ghostscript and
  Pillow to compact the claim PDF and attach uploaded receipts (at most 300 kB in
  all), never `pdftoppm`.
- **`--ds=config.settings.test` sits in `addopts`**, because the container sets
  `DJANGO_SETTINGS_MODULE=config.settings.local` through `.env`, which would
  otherwise take precedence.
- **Fixtures are deliberately narrow:** `make_season`, `make_category` and
  `make_booking_code` create just the rows a test needs; there is no seeded
  reference data. `Reference.get_reference` only finds categories assigned to the
  season, so `make_booking_code` adds that assignment. Tests that create real tours
  or courses need more: nearly every model default (`defaults.get_default_state`
  and friends) resolves through `Season.objects.get(current=True)`, and
  `TourViewSet.queryset` only returns tours starting on or after 1 January of the
  previous year.

### Frontend

```bash
cd webtool/frontend
npm run build     # Production build
npm test          # ng test — vitest + jsdom (@angular/build:unit-test)
npm run watch     # Rebuild on change (development configuration)
```

Specs live next to their subject (`*.spec.ts`); `src/test-setup.ts` polyfills the
browser APIs PrimeNG expects but jsdom lacks.

Version and build time are shown in the page footer. The version lives in
`package.json`; `scripts/build-info.mjs` writes it and a timestamp to the
generated, gitignored `src/app/build-info.ts`.

The timestamp is only refreshed by `npm run package` (the script runs with
`--stamp`), so it names the state that was shipped rather than the last local
build. The `prebuild`/`prestart`/`pretest` hooks run it without arguments:
they keep the version in step with `package.json` but leave the timestamp
alone, and create the file only when it is missing. Bump the minor version
whenever a new ZIP goes to the server.

```bash
npm run package   # build + ZIP in dist/webtool-frontend-v<version>-<date>.zip
```

The ZIP holds the contents of `dist/frontend-new/browser` without a wrapping
folder, ready to unpack into the web root. `scripts/package.ps1` builds it
entry by entry: PowerShell 5.1 writes backslashes into zip paths, which Linux
unpacks as files named `media\primeicons-…` instead of a `media/` folder.

Production build for deployment at the web root — the app is served at `/`,
`src/index.html` already carries `<base href="/">`, so no `--base-href` is needed:

```bash
npm run build     # output: dist/frontend-new/browser
```

The Angular config files (`package.json`, `angular.json`, `tsconfig*.json`,
`proxy.conf.json`) are only tracked thanks to explicit `!` exceptions in the root
`.gitignore` — a blanket `*.json` rule there would otherwise leave them
unversioned.

## Settings

Settings are layered: `base.py` → environment-specific override.

- `local.py` — Docker dev; reads `DATABASE_URL` via `django-environ`, `DEBUG=True`
- `production.py` — Production; `DEBUG=False`, specific `ALLOWED_HOSTS`, CORS whitelist
- `travis.py` — CI; minimal overrides on top of base

All sensitive values (secret key, DB credentials) come from environment variables via `get_env()` in `base.py`.

## Serializer conventions

Frontend serializers use **camelCase** field names (e.g. `startDate`, `guideId`, `stateId`) to match Angular conventions, while Django models use **snake_case**. The mapping is done explicitly in each serializer's field declarations.