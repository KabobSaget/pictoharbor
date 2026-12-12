# PictoHarbor

A private family photo library with AI descriptions, filename suggestions, review and
approval, collections and search. Each person has a private library, and the family
shares one library called **The Snow Globe**.

> **Status: Production Foundation, Phase 2 of 6 (identity and database).**
> Not ready for public hosting yet. Two development-only parts remain and are replaced
> in later phases:
> - Photos are stored on local disk (private Amazon S3 in Phase 3).
> - AI analysis runs inside the API process (SQS workers with Amazon Bedrock in Phase 4).

## What works today

- Sign-in through **Amazon Cognito** (managed login, MFA, password recovery; invite-only).
  PictoHarbor never sees passwords.
- Every user gets **My Library** (private) and membership in **The Snow Globe** (shared).
- Upload up to 100 photos per batch (40 MB each). Each file is checked to make sure it is a real image;
  rejected files are listed with a reason.
- Reads the EXIF capture date and camera, and detects duplicates (SHA-256) within each library.
- AI description, category, tags, visible text, confidence and a suggested filename
  (stored with provider, model and prompt version).
- Review: approve (rename the display name, file into a collection) or reject. Originals
  are never renamed or changed.
- Search by filename, description, tags, visible text and category. The web app filters by
  status and collection; the API also filters by category.
- Share your photos to The Snow Globe, or remove them again (your original is kept).
- **Trash → Delete forever** to free storage. Nothing is ever deleted automatically.
- Account deletion (`POST /api/me/delete`, API only for now) removes everything the user
  uploaded. An admin then removes the person's login in Cognito (automated in Phase 5).

## Installable app and contact page

- **Install it like an app** on Android, iPhone, iPad and Windows: in Chrome or Edge choose
  **Install app** in the PictoHarbor header (or the browser's install icon); on iPhone/iPad
  use Safari's **Share → Add to Home Screen**. Installing needs HTTPS, so it works once the
  site is published at `pictoharbor.pixelpeaktools.com` (Phase 5) or on `localhost`.
- The app caches only its own screens and icons. Photos and API data are never stored offline.
- **Contact page** (`/contact`, no sign-in needed): links to the GitHub issue forms, private
  security reporting, and public comments through [giscus](https://giscus.app).
  To switch comments on:
  1. **On GitHub** (repo **Settings → General → Features**), tick **Discussions**.
  2. **On GitHub**, install the [giscus app](https://github.com/apps/giscus) for
     `KabobSaget/pictoharbor` only.
  3. **On giscus.app**, enter `KabobSaget/pictoharbor`, pick the **Announcements** category,
     and copy the `data-repo-id`, `data-category` and `data-category-id` values into
     `frontend/.env.local` as `VITE_GISCUS_REPO_ID`, `VITE_GISCUS_CATEGORY` and
     `VITE_GISCUS_CATEGORY_ID`.
- **Issue forms** for bug reports and feature requests live in `.github/ISSUE_TEMPLATE/` and
  appear on GitHub once this work is merged into `main`.

## Who can do what

| Action | Private library | The Snow Globe |
|---|---|---|
| See photos | Owner only | Every family member |
| Upload | Owner | Every family member |
| Approve, reject, rename, retry AI | Owner | The photo's uploader, or a family admin |
| Add to a collection | Owner | Every family member |
| Move to Trash / delete forever | Owner | The photo's uploader, or a family admin |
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
- [CHANGELOG.md](CHANGELOG.md): what changed in each release
- [CONTRIBUTING.md](CONTRIBUTING.md): how to propose changes
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md): Contributor Covenant 3.0

Dependabot (`.github/dependabot.yml`) opens weekly pull requests to keep Python, npm,
GitHub Actions and Docker dependencies up to date.

## License

Private project. Add an explicit license before distributing.
