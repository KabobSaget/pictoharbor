# Changelog

## 0.2.2 — Installable app, contact page, issue forms (2026-12-12)

Built now; published with the back end in Phase 5.

### Added
- Installable web app: manifest, original PictoHarbor icons (standard and maskable), a
  service worker that caches only the app's own files (never photos or API data), and an
  **Install app** button when the browser offers installation.
- Public **Contact** page with links to issue forms and private security reporting, and
  optional giscus comments (switched on by three settings in `frontend/.env.local`).
- Header navigation (Library, Contact) and the app icon in the header.
- GitHub issue forms: bug report and feature request, with a privacy reminder and a
  Code of Conduct agreement; blank issues turned off and a private security link added.
- Tests for the manifest, service worker rules, contact page and navigation (18 frontend tests).

### Changed
- Links use the app's colour instead of the browser default.
- On narrow screens the header stacks so navigation stays readable.

## 0.2.1 — Phase 2 review (2026-12-12)

### Added
- `CODE_OF_CONDUCT.md` (Contributor Covenant 3.0) with a private reporting address.
- `CONTRIBUTING.md` (branches, checks, database changes, security reporting).
- `.github/dependabot.yml`: weekly update pull requests for pip, npm, GitHub Actions and Docker.
- Test that the sign-in callback runs only once.

### Changed
- CI uses the current releases of GitHub's actions: `checkout@v7`, `setup-python@v7`,
  `setup-node@v7`.
- `docker compose` no longer fails when `.env` or `frontend/.env.local` is missing.
- README: corrected which filters the web app offers, who can remove a shared photo, and how
  account deletion works today; links to the new documents.

### Fixed
- Signing in could fail during local development with a "no matching state" error, because
  React runs start-up code twice in development and the Cognito redirect was processed twice.

## 0.2.0 — Phase 2: identity and database (2026-12-12)

### Added
- Amazon Cognito sign-in. The API checks each access token's signature, issuer, app
  client, token type and expiry; only RS256 tokens are accepted. Auth fails closed if
  Cognito isn't configured.
- Internal user accounts mapped from Cognito, created on first sign-in.
- Private **My Library** for each person and the shared family library **The Snow Globe**.
  Admin rights follow the Cognito group `pictoharbor-admins`.
- PostgreSQL schema with Alembic baseline migration (16 tables, foreign keys, indexes,
  per-library uniqueness) and seeded categories.
- Per-library permissions on every endpoint; other people's photos return "Not found".
- Share to / remove from The Snow Globe without copying or deleting the original.
- Trash, restore, delete forever and empty Trash, with storage freed and reported.
- Account deletion (`POST /api/me/delete`).
- Audit log of uploads, reviews, shares, deletions and account changes.
- AI results stored with provider, model and prompt version; failed runs are recorded.
- Upload validation: real-image check, decompression-bomb limit, per-file rejection reasons.
- Security headers, strict CORS, generic error responses.
- New React + TypeScript web app with Cognito sign-in (PKCE), library switcher, review,
  collections, search, Trash and sharing.
- GitHub Actions CI: formatting, lint, strict type checks, tests against PostgreSQL,
  frontend lint/type/test/build, dependency vulnerability scans.
- `DATABASE.md` (schema, migrations, rollback, backup and restore).

### Changed
- `app/main.py` split into `api/`, `auth/`, `core/`, `db/` and `services/`.
- Dependencies upgraded to current releases (fixes known Starlette and PyJWT advisories).
- Duplicate detection is now per library instead of global.
- The analysis screen refreshes only while a photo is being analyzed (was every 10 s).
- The container runs as a non-root user and has a health check.

### Fixed
- Camera photos had no capture date: EXIF `DateTimeOriginal` was read from the wrong place.
- HEIC/HEIF photos were reported as "configure OPENAI_API_KEY"; they now show
  "Format not supported yet".
- Skipped uploads (wrong type, empty, too large) were dropped silently.

### Removed
- The original single-page HTML UI (`app/static/index.html`), replaced by `frontend/`.
- SQLite support.

## 0.1.0 — MVP (Phases 1–4 web starter)

Upload, EXIF, OpenAI analysis, filename suggestions, review, collections and search on
SQLite and local disk.
