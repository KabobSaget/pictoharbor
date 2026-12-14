# PictoHarbor

A private family photo library with AI descriptions, captions, tags, albums and search.
Think Apple Photos minus the Apple, or Google Photos minus the Googling. Each person has a private library, and the family
shares one library called **The Snow Globe**.

> **Status: Production Foundation, Phase 5 of 6 (free self-hosted deployment).**
> Runs on the family's Linux PC with free, open-source software; see [SELF_HOSTING.md](SELF_HOSTING.md).

## Screenshots

| Library (light) | Library (dark) |
| --- | --- |
| ![My Library in the light theme: sidebar, category chips and photos grouped by month](docs/screenshots/library-light.jpg) | ![My Library in the dark theme](docs/screenshots/library-dark.jpg) |

| Photo viewer with Caption This | Phone |
| --- | --- |
| ![Photo viewer with the Caption This form: name, album, location, tags and AI tag suggestions](docs/screenshots/photo-viewer.jpg) | ![My Roll on a phone, with the bottom tab bar](docs/screenshots/phone.jpg) |

| Tag folders ("Tag, You're It") |
| --- |
| ![Tag folders: one tile per tag used on two or more photos](docs/screenshots/tag-folders.jpg) |

Sample photos only: some are AI-generated, some are public domain, and some are the
family's own. See [docs/screenshots/CREDITS.md](docs/screenshots/CREDITS.md).

## What works today

- Sign-in through **Amazon Cognito** (managed login, MFA, password recovery; invite-only).
  PictoHarbor never sees passwords.
- Every user gets **My Roll** (their private library) and membership in **The Snow Globe** (shared).
- Resumable uploads straight from the browser to **private photo storage** (Garage when
  self-hosted, or Amazon S3; up to 100 MB per
  photo): progress bars, pause and resume, automatic retries, and duplicates skipped before
  uploading. Each file is checked with SHA-256 and confirmed to be a real image.
- Thumbnails (400 px and 1,600 px WebP) for fast browsing; originals download on request.
- Background processing with SQS-compatible queues (ElasticMQ self-hosted) and workers: retries (30 s, then 2 min), dead-letter
  queues, a transactional outbox, and a Retry button if processing fails. See [WORKERS.md](WORKERS.md).
- iPhone HEIC/HEIF photos get thumbnails and AI analysis.
- AI descriptions with a free local model through **Ollama** (Qwen2.5-VL 3B by default);
  Amazon Bedrock, OpenAI or "no AI" also supported.
- Reads the EXIF capture date and camera, and detects duplicates (SHA-256) within each library.
- AI description, category, tags, visible text, confidence and a suggested filename
  (stored with provider, model and prompt version).
- Photos are sorted into 14 everyday categories: People, Cats, Dogs, Other animals,
  Cars & vehicles, Nature, Places & travel, Parties & holidays, Sports & games, Food,
  Home & things, Art & crafts, Documents & screenshots, and Everything else.
- A familiar photo-library layout like Apple Photos, Google Photos, Flickr and Lightroom,
  with punny names (see the decoder below): a sidebar for your libraries, albums, tag
  folders and Recently Regretted (a bottom tab bar on phones); photos grouped by month in a
  justified grid that keeps each photo's shape; category filter chips; and a full-screen
  viewer with arrow-key navigation. Square-cornered buttons. Light and dark themes follow
  your device, or pick one in the sidebar.
- **No approval step.** Photos appear as soon as the AI has looked at them, named after
  what's in them. Originals are never renamed or changed.
- **Caption This** on every photo: change its name, add it to an album, type where it was
  taken, and add tags. The AI suggests tags you can add with one tap; you choose the real ones.
- **Tag folders:** any tag used on two or more photos gets its own folder ("Tag, You're It").
- Search by filename, description, tags (yours and the AI's ideas), location, visible text
  and category.
- Share your photos to The Snow Globe, or remove them again (your original is kept).
- **Recently Regretted (Trash) → Delete forever** to free storage. Nothing is ever deleted automatically.
- Account deletion (`POST /api/me/delete`, API only for now) removes everything the user
  uploaded. An admin then removes the person's login in Cognito (to be automated later).

## Name decoder

PictoHarbor's names are friendly jabs at Apple Photos and Google Photos. Every one keeps an
icon or a plain word beside it.

| In PictoHarbor | Plain meaning | The joke |
| --- | --- | --- |
| My Roll | Your private library | Apple's "Camera Roll", minus the camera |
| The Snow Globe | The shared family library | Everyone's in it |
| Recollections | Albums | Google Photos calls albums "Collections" |
| Tag, You're It | Tag folders | Tag a photo, and it's "it" |
| Recently Regretted | Trash | Apple's "Recently Deleted" |
| Caption This | Edit a photo's name, album, location and tags | The internet's favorite game |
| Developing | Still being processed | Like film in a darkroom |
| Daylight / Darkroom / Auto exposure | Light / dark / match-device theme | Camera settings |
| "Search like it's Google (it isn't)" | Search box | It really isn't |

## Photo storage

| Rule | Setting |
|---|---|
| Public access | All four S3 Block Public Access settings on; no ACLs (bucket owner enforced) |
| Encryption | SSE-S3 (AES-256) at rest; HTTPS-only bucket policy in AWS |
| Access | Only the API/worker roles (`app/services/s3_setup.py: app_access_policy`); people get 15-minute upload links and 5-minute view links |
| Originals | Never overwritten; S3 Intelligent-Tiering |
| Thumbnails | S3 Standard (can be regenerated) |
| Deleted photos | "Delete forever" removes the file; a hidden copy is kept 30 days, then removed |
| Abandoned uploads | Removed after 3 days |
| Largest photo | 100 MB |

The same rules are applied to the local emulator by `python -m scripts.configure_local_aws`
(it refuses to run against real AWS). The table describes Amazon S3; the self-hosted
Garage differences are listed in [SELF_HOSTING.md](SELF_HOSTING.md).

## Installable app and contact page

- **Install it like an app** on Android, iPhone, iPad and Windows: in Chrome or Edge choose
  **Install app** in the PictoHarbor header (or the browser's install icon); on iPhone/iPad
  use Safari's **Share → Add to Home Screen**. Installing needs HTTPS, so it works once the
  site is published at `pictoharbor.pixelpeaktools.com` or on `localhost`.
- The app caches only its own screens and icons. Photos and API data are never stored offline.
- **Contact page** (`/contact`, no sign-in needed): an **Email us** button and an **Ask for an
  invitation** button (both go to pictoharbor@pixelpeaktools.com, so no GitHub account is needed),
  then links to the GitHub issue forms, private
  security reporting, and public comments through [giscus](https://giscus.app), stored in
  this repo's GitHub Discussions (**Announcements** category). Discussions and the giscus app
  are on for `KabobSaget/pictoharbor`; the IDs are built in (see `frontend/.env.example` to
  override them or turn comments off).
- **Issue forms** for bug reports and feature requests live in `.github/ISSUE_TEMPLATE/` and
  appear on GitHub once this work is merged into `main`.

## Who can do what

| Action | Private library | The Snow Globe |
|---|---|---|
| See photos | Owner only | Every family member |
| Upload | Owner | Every family member |
| Caption This (name, location, album, tags), retry AI | Owner | The photo's uploader, or a family admin |
| Add to a collection | Owner | Every family member |
| Move to Recently Regretted / delete forever | Owner | The photo's uploader, or a family admin |
| Remove a shared photo from The Snow Globe | — | The person who shared it, the photo's owner, or a family admin |

Family admins are the members of the Cognito group `pictoharbor-admins`. Anything you
aren't allowed to see is answered with "Not found", so photo IDs can't be guessed.

## Local development (free, no AWS costs)

Requirements: Docker Desktop, or Python 3.12+, Node 22 and PostgreSQL 16.

1. Copy the settings files, then fill in the Cognito dev pool IDs (ask the project owner):
   ```bash
   cp .env.example .env
   cp frontend/.env.example frontend/.env.local
   ```
2. Start everything:
   ```bash
   docker compose up --build
   ```
3. Open http://localhost:5173 and sign in.

The local stack includes a free S3 and SQS emulator (moto) on port 5000 and a background
worker. Photos and queued jobs live only in memory and disappear when the emulator restarts.

Without Docker:

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload            # API on :8000 (docs at /docs)
cd frontend && npm ci && npm run dev     # web app on :5173
```

## Tests and checks

```bash
# Backend (needs a PostgreSQL database for tests)
export TEST_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/pictoharbor_test
ruff format --check . && ruff check . && mypy app tests && pytest -q && pip-audit -r requirements.txt

# Frontend
cd frontend && npm run lint && npm run typecheck && npm test && npm run build && npm audit
```

GitHub Actions runs all of these on every pull request (`.github/workflows/ci.yml`).

## Project layout

```
app/          FastAPI backend: api/ routes, auth/ (Cognito), core/ settings, db/ models, services/
migrations/   Alembic database migrations (see DATABASE.md)
frontend/     React + TypeScript web app (Vite)
tests/        Backend tests (run against real PostgreSQL)
```

More documentation:

- [DATABASE.md](DATABASE.md): schema, migrations, rollback, backup and restore
- [SELF_HOSTING.md](SELF_HOSTING.md): free setup on the family server
- [RUNBOOK.md](RUNBOOK.md): what to do when something goes wrong
- [WORKERS.md](WORKERS.md): background jobs, retries, failure recovery
- [CHANGELOG.md](CHANGELOG.md): what changed in each release
- [CONTRIBUTING.md](CONTRIBUTING.md): how to propose changes
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md): Contributor Covenant 3.0

Dependabot (`.github/dependabot.yml`) opens weekly pull requests to keep Python, npm,
GitHub Actions and Docker dependencies up to date.

## License

The PictoHarbor source code is released under the [MIT License](LICENSE).

The license covers the code only. Photos, videos and captions stored in a running
PictoHarbor library belong to the people who uploaded them and are not part of this
repository. The sample screenshots in `docs/screenshots/` keep the licenses listed in
[CREDITS.md](docs/screenshots/CREDITS.md).
