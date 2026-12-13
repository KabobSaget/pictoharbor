# Database

PictoHarbor uses **PostgreSQL 16** with **SQLAlchemy 2.x** models (`app/db/models.py`) and
**Alembic** migrations (`migrations/`). SQLite is not supported.

## Tables

| Table | Holds |
|---|---|
| `users` | One row per Cognito user: internal UUID ↔ Cognito `sub`, email, admin flag, deletion time |
| `libraries` | Personal libraries (one per user) and the single family library, The Snow Globe |
| `library_members` | Who belongs to which library, with role `owner`, `admin` or `member` |
| `assets` | Photos: owning library, uploader, original and display filenames, storage key, SHA-256, status, location (typed by people; added by `0005`), trash time |
| `asset_metadata` | EXIF capture time, camera, dimensions, selected EXIF fields |
| `ai_analyses` | Every AI run: provider, model, prompt version, description, tags, visible text, confidence, errors |
| `categories` | The fixed category list: People, Cats, Dogs, Other animals, Cars & vehicles, Nature, Places & travel, Parties & holidays, Sports & games, Food, Home & things, Art & crafts, Documents & screenshots, Everything else (seeded by `0001`, renamed by `0004`) |
| `tags`, `asset_tags` | Per-library tags and which photos carry them. Since 0.8.0 people choose tags (`user`); the AI's ideas stay in `ai_analyses.tags` as suggestions. Older rows may say `ai` |
| `collections`, `collection_assets` | Per-library collections and their photos |
| `library_shares` | Photos shared from a personal library into The Snow Globe |
| `naming_presets` | Filename patterns per library (default `{date}_{subject}`) |
| `filename_suggestions` | Suggested names per analysis |
| `review_actions` | Approve / reject decisions from before 0.8.0 (photos no longer need approval) |
| `audit_events` | Security-relevant actions (never tokens or image data) |
| `upload_sessions` | Resumable uploads to S3: who, which library, file size and SHA-256, part size, status, expiry (Phase 3) |
| `upload_parts` | The SHA-256 of each upload part, signed into its S3 upload link (Phase 3) |
| `storage_locations` | Where each photo's files live in S3: original, 400 px and 1,600 px thumbnails, storage class (Phase 3) |

| `jobs` | Background work: kind, photo, status, attempts, last error, worker claim, next retry time (Phase 4) |
| `outbox_events` | Transactional outbox: job messages waiting to be sent to SQS (Phase 4) |

`ai_analyses.job_id` is unique, so a duplicated job can never save the same result twice.
NAS import tables arrive in Phase 6.

**Tenant isolation:** every photo, tag, collection and preset has a `library_id`. All
queries go through `app/services/access.py`, which only returns rows from libraries the
signed-in user belongs to. Duplicate detection is per library, so one person's upload
never reveals what another person has.

## Running migrations

```bash
alembic upgrade head          # apply all migrations
alembic current               # show the applied revision
alembic check                 # fail if models and migrations have drifted
```

The self-hosted API runs `alembic upgrade head` each time it starts
(`deploy/selfhost/compose.yaml`), before it accepts requests.

## Writing a migration safely

1. Change `app/db/models.py`.
2. `alembic revision --autogenerate -m "short description"`, then **read and edit** the file.
3. Prefer additive, backward-compatible steps: add nullable columns, backfill, then add
   constraints in a later migration. Never rename or drop a column in the same release
   that stops using it.
4. Write a real `downgrade()` wherever practical. If a downgrade would lose data, say so
   in the migration's docstring.
5. Run `alembic upgrade head`, `alembic downgrade -1`, `alembic upgrade head` and the
   test suite (the tests also check up/down and drift).

## Rolling back

- **Code only:** redeploy the previous image. Migrations are additive, so older code
  keeps working against the newer schema.
- **Schema:** `alembic downgrade <revision>`, only after a backup. Downgrading the
  baseline (`0001`) drops every table.

## Backup and restore

- **Self-hosted production:** a nightly `pg_dump` to the Synology, kept 30 days (the `backup`
  service; see [SELF_HOSTING.md](SELF_HOSTING.md)). Run one by hand before an upgrade:
  `docker compose exec backup backup.sh`.
- **Local:**
  ```bash
  pg_dump -Fc -d "$DATABASE_URL_PLAIN" -f pictoharbor.dump
  pg_restore --clean --if-exists -d "$DATABASE_URL_PLAIN" pictoharbor.dump
  ```
  (`DATABASE_URL_PLAIN` is the URL without `+psycopg`, e.g. `postgresql://user:pass@host/db`.)
- Restore steps are in [SELF_HOSTING.md](SELF_HOSTING.md) and [RUNBOOK.md](RUNBOOK.md).

Photo files are not in the database. Self-hosted, the same nightly backup copies them and
keeps deleted files 30 days.
