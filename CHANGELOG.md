# Changelog

## 0.8.1 — MIT License (2026-12-14)

### Added
- MIT License ([LICENSE](LICENSE)), the same license Fore Less uses. The README's
  License section now explains that it covers the code only, not anyone's photos.
- `pyproject.toml` lists the license (`license = "MIT"`).
- A test (`tests/test_version.py`) that fails if the version number in the API,
  `pyproject.toml` or the frontend package files doesn't match this change log.

### Fixed
- Version numbers now agree everywhere at 0.8.1. `pyproject.toml` still said 0.2.0, and
  the API and frontend said 0.8.0.

## 0.8.0 — Captions, tag folders and puns (2026-12-13)

Photos no longer wait for approval, every photo gets a Caption This form, and the app
picks up punny names that tease Apple Photos and Google Photos.

### Added
- **Caption This** in the photo viewer: name, album (pick one or type a new one), location
  and tags, saved together with one button.
- **Tags you type.** The AI's tag ideas show as one-tap suggestions ("The AI suggests") and
  are no longer added automatically.
- **Tag folders ("Tag, You're It"):** any tag on two or more photos gets a folder in the
  sidebar and on its own page, with a cover photo (a different one per folder when possible).
  Tapping a tag in the viewer opens its folder.
- Location is searchable, and so are the AI's suggested tags.
- API: `PATCH /api/assets/{id}` (name, location, album, tags), `GET /api/libraries/{id}/tags`
  and a `tag` filter on `GET /api/libraries/{id}/assets`. Photos now include `location` and
  `suggested_tags`.
- Database migration `0005`: adds `assets.location` and approves every photo that was
  waiting for review.
- Punny names, with a decoder table in the README: My Roll, Recollections (albums),
  Tag, You're It, Recently Regretted (Trash), Developing,
  Daylight / Darkroom / Auto exposure, and "Search like it's Google (it isn't)".
- Tests: 124 backend, 42 frontend (captions, tags, tag folders, the migration, and the
  browser rule that allows PATCH).

### Changed
- **No approval step.** Photos appear as soon as the AI has looked at them, named with its
  suggestion (unless someone already renamed them). Originals are never changed.
- Square-cornered buttons, chips, fields and panels (3–4 px corners) for a sharper, more
  formal look.
- The API's browser rules (CORS) now allow `PATCH`, which Caption This needs.
- App version 0.8.0 (API and web app). Also fixed `frontend/package-lock.json`, which still said 0.6.0.

### Removed
- The Review page, the Review tab and the Approve / Reject buttons. (The old
  `POST /api/assets/{id}/decision` endpoint still works for scripts.)

## 0.7.0 — Photo-library look (2026-12-13)

Replaces the playful 0.6.0 design with a calmer layout modeled on Apple Photos, Google Photos,
Flickr and Lightroom.

### Added
- Sidebar with Libraries (My Library, The Snow Globe), Albums, Review (with a count) and
  Trash; a bottom tab bar on phones.
- Photos grouped by month ("July 2024") in a justified grid: rows line up and every photo keeps
  its shape, as on Flickr.
- Category filter chips under the search box (only categories that have photos, with counts).
- Full-screen photo viewer: previous and next buttons, left and right arrow keys, and an Info
  panel with the details, review, sharing and Trash actions. Tap a tag to find matching photos.
- Light and dark themes: follow the device, or choose one in the sidebar (remembered on that
  device).
- "Show more photos" when a library has more than 120.
- Tests: 37 frontend (justified grid sizing, month grouping, tag search, review controls).
- Screenshots in the README (light, dark, photo viewer, phone) with realistic sample photos,
  and `docs/screenshots/CREDITS.md` listing each photo's source and license.

### Changed
- Approve and Reject show only for photos that are waiting for a decision (or were rejected),
  not for photos that are already approved.
- Plainer, shorter wording in uploads and photo details.
- System fonts (San Francisco, Segoe UI, Roboto) replace the bundled Fredoka and Nunito.
- App version 0.7.0 (API and web app). No database or API changes.

### Removed
- The "What's inside" category tiles, emoji stickers, falling snow and painted stripe.
- The `@fontsource/fredoka` and `@fontsource/nunito` packages.

## 0.6.1 — Email on the contact page (2026-12-13)

### Added
- Contact page: big **Email us** and **Ask for an invitation** buttons, so family members
  without a GitHub account can write in. Both go to pictoharbor@pixelpeaktools.com, which
  forwards to the Pixel Peak Tools inbox. The invitation email opens with a short template
  (name and sign-in email address).
- GitHub's "New issue" page now also offers "Email us instead".

### Changed
- The contact page leads with email; GitHub issues and comments sit under "If you use GitHub".
- Security reports go to security@pixelpeaktools.com and Code of Conduct reports to
  conduct@pixelpeaktools.com (CONTRIBUTING.md, CODE_OF_CONDUCT.md), instead of the inbox's
  Gmail address.

## 0.6.0 — A friendlier, more playful app (2026-12-13)

### Added
- New look in the Pixel Peak Tools style: warm paper background, Fredoka headings, Nunito text
  and the coral, gold, teal, blue and lavender palette. Both fonts are free (SIL Open Font
  Licence) and bundled with the app, so no font requests go to other websites.
- Two big buttons at the top switch between **My Library** and **The Snow Globe**. The Snow
  Globe has gentle falling snow, which stops when a device asks for reduced motion.
- Each library opens on picture tiles, one per category, showing the newest photo as a cover,
  an emoji sticker and how many photos are inside. Tap a tile to see its photos; a big
  "Back to all categories" button returns.
- "All photos", "Albums", "Needs a look" (photos waiting for review) and "Trash" shortcuts.
- Tap any photo to see it bigger.
- New API endpoint `GET /api/libraries/{id}/categories` (photo count and cover per category,
  Trash not counted, members only).
- Built for ages 8 to 80: text at least 18 px, buttons at least 48 px tall, strong contrast,
  clear keyboard focus, plain words.
- Tests: 117 backend (category migration, tiles, old-name mapping) and 37 frontend
  (category tiles, emoji for every category, photo cards).

### Changed
- Categories are now family-friendly, with Cats and Dogs split out: People, Cats, Dogs, Other
  animals, Cars & vehicles, Nature, Places & travel, Parties & holidays, Sports & games, Food,
  Home & things, Art & crafts, Documents & screenshots, Everything else. Migration `0004`
  moves existing photos to the new names (for example Animals becomes Other animals, and
  Documents and Screenshots join as Documents & screenshots).
- The AI prompt (version `2026-12-13.1`) uses the new list. Older or unexpected answers are
  mapped to the closest category, or to Everything else.
- Upload, review and Trash messages use plainer words ("Added!", "Already here, so skipped",
  "Words in the photo"). Photo details no longer use dot separators.
- The admin job panel is folded away under "Behind the scenes".
- App version 0.6.0 (API and web app).

## 0.5.3 — Dependency hold (2026-12-12)

### Changed
- Dependabot no longer proposes TypeScript 7. typescript-eslint 8.75 (the lint tool) supports
  TypeScript below 6.1 only, so the TypeScript 7 update failed `npm ci` in CI. TypeScript stays
  on 6.0.3 until typescript-eslint adds support.

## 0.5.2 — Setup fix (2026-12-12)

### Fixed
- `setup.sh` stopped with "Snow: command not found": `FAMILY_LIBRARY_NAME` in
  `deploy/selfhost/env.example` is now quoted, so bash can read the name's spaces.
  A new test checks that every value with spaces is quoted.
- SELF_HOSTING.md: Docker is no longer assumed to be installed; the guide now links
  Docker's official Ubuntu install steps.
- SELF_HOSTING.md and RUNBOOK.md: Cloudflare steps use the dashboard's current wording
  (Networking → Tunnels → Routes → Published application; Tunnel token → Rotate token).

## 0.5.1 — Setup guide fixes (2026-12-12)

### Changed
- SELF_HOSTING.md: giscus needs no repository variables (its values are built in), and the
  Pages workflow runs once `feature/production-foundation` is merged into `main`.

## 0.5.0 — Phase 5: free self-hosted deployment (2026-12-12)

PictoHarbor now runs on the family's Linux PC with free, open-source software instead of paid
AWS services (about $28–55 a month avoided). Sign-in stays on Amazon Cognito's free tier.

### Added
- `deploy/selfhost/`: Docker Compose for the family server with PostgreSQL 16, Garage
  (S3-compatible storage), ElasticMQ (SQS-compatible queues saved to disk), Ollama (local AI),
  the API, the worker, a Cloudflare Tunnel and nightly backups. `setup.sh` generates every
  password and key on the PC, gives the app key owner rights on its bucket, and checks each service.
- Ollama AI provider (`AI_PROVIDER=ollama`, default model `qwen2.5vl:3b`; `moondream` for
  speed). Photos never leave the server.
- Lost-message recovery: when a queue is empty but a job has waited 15 minutes, the API sends
  its message again (duplicates are dropped by the job claim).
- The API queues the expired-upload cleanup once a day by itself (no external scheduler).
- Nightly backups to the Synology: database dumps and deleted photos kept 30 days, plus an
  exact copy of current photos. One-way; the NAS stays private.
- GitHub Pages deployment (`.github/workflows/pages.yml`) with a Content Security Policy that
  allows only the API, photo storage, Cognito and giscus, plus a 404 page so deep links work.
- Dependabot now also updates the self-hosted Docker images.
- `SELF_HOSTING.md` (setup steps naming each app and website), `RUNBOOK.md` (problems and fixes)
  and `scripts/configure_selfhosted.py`.
- Tests: 111 backend (16 new for Ollama, Garage mode, recovery, ElasticMQ settings, Compose
  safety and secrets) and 31 frontend (CSP).

### Changed
- Storage works with Garage: storage classes, SSE-S3 and signed per-part checksums are skipped
  there; the API still checks every finished file's SHA-256.
- Public addresses use first-level subdomains (`pictoharbor-api`, `pictoharbor-files`), which
  Cloudflare's free certificate covers.
- API version 0.5.0. README, WORKERS.md and DATABASE.md describe the self-hosted setup.

### Removed
- Plans for Terraform, ECS Fargate, RDS, API Gateway and CloudWatch. The AWS-compatible code
  paths stay, so a later move to AWS needs only settings.

## 0.4.0 — Phase 4: background workers (2026-12-12)

### Added
- Background worker (`python -m worker`) that long-polls Amazon SQS and processes photos:
  image check, EXIF, thumbnails and AI analysis. Runs as its own service (ECS Fargate in
  Phase 5, scaling to zero when idle).
- Transactional outbox: the photo, its job and the job's message are saved in one database
  transaction; the API sends messages right away and re-sends unsent ones every 30 seconds.
- Retries approved on 12 Dec 2026: 3 attempts, 30 seconds then 2 minutes apart; after the
  last failure the photo shows "Processing failed" with a Retry button and a copy goes to a
  dead-letter queue (kept 14 days).
- Job claims (leases) renewed every minute, so a crashed worker's job is picked up again;
  graceful shutdown finishes the current job on SIGTERM.
- Duplicate-safe processing: an AI result is unique per job.
- Queues: analysis, ingest (Phase 6) and maintenance, each with a dead-letter queue and
  SQS-managed encryption; daily expired-upload cleanup (`python -m worker cleanup`).
- Amazon Bedrock (Nova Lite) AI provider via the Converse API; the AI now sees the
  1,600 px WebP copy, which works for every photo format.
- HEIC/HEIF support (pillow-heif): thumbnails and AI analysis for iPhone photos.
- Job status on every photo ("Processing", "Retrying (attempt 2 of 3)", "Processing failed",
  "Not a valid image") and an admin **Background processing** panel (`GET /api/admin/jobs`).
- Least-privilege IAM policies for the worker (SQS + Bedrock InvokeModel) and the API (send only).
- Database migration 0003: `jobs`, `outbox_events`, `ai_analyses.job_id`.
- `WORKERS.md`; worker service in Docker Compose; `scripts/configure_local_aws.py` now also
  creates the local queues.
- Tests: 95 backend (21 new for outbox, duplicates, retries, dead letters, crash recovery,
  shutdown, heartbeats, Bedrock format, queue rules) and 29 frontend.

### Changed
- Upload completion streams the file 1 MB at a time to check its SHA-256, instead of loading
  up to 100 MB into the web server's memory.
- A file that isn't a real image is now flagged "Not a valid image" by the worker (and kept for
  its owner to delete) instead of being rejected during upload.
- The Retry button re-queues processing and never creates a second job while one is waiting.
- Moving a photo to Trash cancels its waiting job.

### Removed
- In-process AI analysis (FastAPI BackgroundTasks) and the `analysis_error` /
  `unsupported_format` statuses.
- `scripts/configure_local_bucket.py` (renamed `configure_local_aws.py`).

## 0.3.1 — Contact-page comments on (2026-12-12)

### Changed
- Contact-page comments switched on: giscus is connected to this repo's GitHub Discussions
  (Announcements category) with built-in IDs, one discussion per page (pathname mapping),
  the comment box below the comments, and a light theme to match the app.
- `frontend/.env.example`: giscus settings are now optional overrides, plus
  `VITE_GISCUS_DISABLED=true` to turn comments off.
- README: contact-page section updated (Discussions and giscus are now set up).
- Frontend tests: 28 (default IDs, override and turn-off cases).

## 0.3.0 — Phase 3: private photo storage (2026-12-12)

### Added
- Private Amazon S3 storage for photos, with rules approved on 12 Dec 2026: all public
  access blocked, SSE-S3 encryption, HTTPS-only bucket policy, versioning with a 30-day
  safety window after "Delete forever", abandoned uploads removed after 3 days, CORS
  limited to the app's own addresses.
- Originals stored in S3 Intelligent-Tiering; 400 px and 1,600 px WebP thumbnails in
  S3 Standard, rotated to the camera's orientation.
- Resumable uploads straight from the browser: the file's SHA-256 is checked for duplicates
  before uploading, every 8 MB part carries a SHA-256 that is signed into its 15-minute
  upload link, and the server re-checks the whole file after upload.
- Upload API: start, status, refresh links, complete, cancel. Uploads in progress can be
  resumed after a page reload; another person's upload always returns "not found".
- Web app uploader with per-file progress, pause, resume, retry and cancel.
- "Download original" with a 5-minute link that saves the file under its display name.
- Database migration 0002: `upload_sessions`, `upload_parts`, `storage_locations`.
- Least-privilege IAM policy for the app roles (`app_access_policy`), ready for Phase 5.
- Local S3 emulator (moto) in Docker Compose and `scripts/configure_local_bucket.py`.
- Tests: 74 backend tests (uploads, integrity, resume, isolation, thumbnails, bucket rules)
  and 27 frontend tests; a real Chrome upload across origins was also checked.

### Changed
- Largest photo raised from 40 MB to 100 MB.
- Photos are shown through short-lived S3 links instead of streaming through the API.
- AI analysis reads photos from S3.

### Removed
- Server-side batch upload endpoint (`POST /api/libraries/{id}/assets`) and the image
  streaming endpoint (`GET /api/assets/{id}/image`), replaced by the S3 upload and view links.
- Local-disk photo storage (`DATA_DIR`).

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
