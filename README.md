# PictoHarbor — Phase 1–4 Web MVP

A starter implementation of an AI photo librarian: upload, metadata extraction, AI descriptions/classification, filename proposals, human review, logical collections, and text-based catalog search.

## Current MVP scope

- Browser upload of up to 100 images per batch.
- Original files preserved under generated storage keys.
- SHA-256 exact duplicate detection.
- Basic EXIF capture date and camera metadata extraction.
- Background AI analysis through the OpenAI vision-capable API.
- AI-generated description, category, tags, visible text, confidence, and filename proposal.
- Review / approve / reject workflow.
- Logical collection assignment.
- Search over filename, description, category, tags, and OCR text returned by the vision model.
- Local development storage and SQLite.
- Optional S3-compatible original-file storage using `STORAGE_BACKEND=s3`, `S3_BUCKET`, `AWS_REGION`, and standard AWS credentials. S3 uploads use server-side AES-256 encryption.

## Important implementation boundaries

This is a runnable development MVP, not a production SaaS release. The development default uses local file storage and SQLite. An S3-compatible original-file storage path is included and can be enabled with environment variables. Managed PostgreSQL, authentication/tenant isolation, vector semantic search, mobile clients, desktop NAS agent, and Tailscale integration remain production/development tasks.

Approval updates the catalog's display filename and logical collection. It does not rename or overwrite the immutable original object. This is intentional for safety; production export/sync workers can materialize approved names into user-selected destinations.

## Run locally

Requires Python 3.11+.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Add an OpenAI API key to `.env` to enable AI image analysis. To use cloud object storage, set `STORAGE_BACKEND=s3`, configure `S3_BUCKET` and `AWS_REGION`, and provide AWS credentials through your deployment's secret manager or environment. Without it, uploads are retained and appear as `needs_ai_setup`; add the key and use Retry AI.

Start:

```bash
uvicorn app.main:app --reload
```

Open http://localhost:8000

## Docker

```bash
cp .env.example .env
docker compose up --build
```

Open http://localhost:8000

## Test the workflow

1. Upload up to 100 supported photographs.
2. Wait for background analysis.
3. Review the proposed filename, category, description, and tags.
4. Edit the proposed filename or collection.
5. Approve or reject.
6. Search by a subject, category, description, tag, or visible text.

API docs: http://localhost:8000/docs

## AI behavior

The AI adapter sends the selected image to the configured provider. Do not enable cloud analysis for sensitive photos unless you have reviewed the provider's data handling and your account settings. HEIC/HEIF provider conversion is not implemented in this MVP; convert those files to JPEG or add a tested HEIF decoder/conversion stage before enabling analysis for them.

## Production work required before real personal-library use

1. Add authentication and strict per-user/library authorization.
2. Replace local originals with private S3 buckets, multipart uploads, signed URLs, encryption and lifecycle policies.
3. Move from SQLite to managed PostgreSQL; add migrations.
4. Move background tasks to durable Celery/SQS workers.
5. Add rate limits, quotas, malware/content validation, file size policies and upload abuse protection.
6. Add robust RAW/HEIC decoding and thumbnail generation.
7. Add vector embeddings and pgvector semantic retrieval.
8. Add a secure Tailscale-aware desktop NAS connector. It should run on a trusted machine already on the user's tailnet, read selected NAS folders, and upload via authenticated HTTPS. Never expose SMB to the public internet or place Tailscale auth keys in the cloud web service.
9. Add tests, observability, backup/restore drills, privacy controls, export/delete workflows and security review.

## Tailscale NAS design

The NAS connector is a separate local agent. It accesses NAS shares over the user's existing Tailscale network, watches or scans user-selected directories, computes hashes locally, and transfers approved imports to the cloud using short-lived upload authorization. The cloud application never mounts the NAS directly.

## License

Private project starter. Add an explicit license before distributing.
