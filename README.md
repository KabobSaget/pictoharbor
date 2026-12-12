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
- Upload up to 100 photos per batch (40 MB each). Files are checked to be real images;
  rejected files are listed with a reason.
- EXIF capture date and camera, SHA-256 duplicate detection per library.
- AI description, category, tags, visible text, confidence and a suggested filename
  (stored with provider, model and prompt version).
- Review: approve (rename the display name, file into a collection) or reject. Originals
  are never renamed or changed.
- Search by filename, description, tags, visible text and category; filter by status,
  category and collection.
- Share your photos to The Snow Globe, or remove them again (your original is kept).
- **Trash → Delete forever** to free storage. Nothing is ever deleted automatically.
- Account deletion (`POST /api/me/delete`) removes everything the user uploaded.

## Who can do what

| Action | Private library | The Snow Globe |
|---|---|---|
| See photos | Owner only | Every family member |
| Upload | Owner | Every family member |
| Approve, reject, rename, retry AI | Owner | The photo's uploader, or a family admin |
| Add to a collection | Owner | Every family member |
| Move to Trash / delete forever | Owner | The photo's uploader, or a family admin |
| Remove a shared photo from The Snow Globe | — | The person who shared it, or a family admin |

Family admins are the members of the Cognito group `pictoharbor-admins`. Anything you
aren't allowed to see is answered with "Not found", so photo IDs can't be guessed.

## Local development (free, no AWS costs)

Requirements: Docker Desktop, or Python 3.12+, Node 22 and PostgreSQL 16.

1. Copy the settings files and fill in the Cognito dev pool IDs:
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

See [DATABASE.md](DATABASE.md) for the schema and migration rules and
[CHANGELOG.md](CHANGELOG.md) for what changed in each phase.

## License

Private project. Add an explicit license before distributing.
