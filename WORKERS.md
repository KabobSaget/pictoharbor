# Background workers

PictoHarbor processes photos in the background: checking that each upload is a real image,
reading EXIF, making thumbnails and running AI analysis. The web server only records the
upload and queues the work, so uploads return quickly and nothing is lost if a server restarts.

## How a job flows

1. **Upload completes.** In one PostgreSQL transaction the API saves the photo, a row in
   `jobs`, and a row in `outbox_events`. All three are saved, or none are.
2. **Outbox relay.** Right after the request, and every 30 seconds as a safety net, the API
   sends unsent outbox rows to SQS (`app/services/jobs.py: publish_pending`). If SQS is down the
   rows wait; a job can never exist without its message.
3. **Worker.** `python -m worker` long-polls SQS (20-second waits), claims the job in
   PostgreSQL, does the work and saves the results **and** "completed" in one transaction.
4. **Message deleted** only after that transaction commits.

Messages contain only `{"job_id": "…"}`: never image data or personal details.

## Queues

| Queue | Used for |
|---|---|
| `…-analysis` | New photos and the Retry button (`process_asset`) |
| `…-ingest` | NAS imports (Phase 6) |
| `…-maintenance` | Daily cleanup of expired uploads (`python -m worker cleanup`) |

Each has a dead-letter queue (`…-dlq`, kept 14 days). Queues use SQS-managed encryption,
a 5-minute visibility timeout and 20-second long polling (`app/services/sqs_setup.py`).

## Job states

| State | Meaning | Shown to people |
|---|---|---|
| `queued` | Waiting for a worker, or waiting for its next retry | "Processing" or "Retrying (attempt 2 of 3)" |
| `processing` | A worker holds a 5-minute claim, renewed every minute | "Processing" |
| `completed` | Results saved | Ready for review (or "Not a valid image") |
| `failed` | All 3 attempts failed | "Processing failed" with a **Retry** button |
| `cancelled` | The photo was moved to Trash first | Nothing |

## Failure recovery

| Situation | What happens |
|---|---|
| A step fails (for example the AI service times out) | Error saved on the job; retried after **30 s**, then **2 min** (3 attempts in total) |
| All 3 attempts fail | Job `failed`; photo shows "Processing failed" + Retry; a copy of the message goes to the dead-letter queue |
| The same message arrives twice | The second copy sees the job is finished (or claimed) and is dropped; an AI result is unique per job, so it can't be saved twice |
| A worker crashes mid-job | Its claim expires after 5 minutes; the message reappears and another worker takes over |
| A worker is stopped (deploy, scale-in) | On SIGTERM it stops taking new messages and finishes the current job (ECS `stopTimeout` 120 s) |
| SQS is unreachable during an upload | The outbox row stays unsent and the 30-second sweep sends it later |
| A file isn't a real image | The photo is marked "Not a valid image". Nothing is deleted automatically |
| A message is malformed | Logged and dropped |

SQS's own redrive (`maxReceiveCount` 5) sits above the app's 3 attempts, so it only catches
crash loops the app never got to record.

## Running locally

`docker compose up` starts a `worker` service next to the API. To run one by hand:

```bash
python -m worker            # process jobs until stopped (Ctrl+C finishes the current job)
python -m worker cleanup    # queue the expired-upload cleanup
```

Set `AI_PROVIDER=bedrock` (AWS credentials needed) or `AI_PROVIDER=openai` with
`OPENAI_API_KEY` to turn on AI descriptions; with `none`, photos still get thumbnails and EXIF.

## Monitoring

- Admins see **Background processing** in the web app: waiting, working, failed, dead-letter
  messages, unsent outbox entries and the oldest waiting job (`GET /api/admin/jobs`).
- Logs include job IDs, outcomes and error types only.
- Phase 5 adds CloudWatch alarms on dead-letter queue depth, oldest message age and failed jobs,
  and an EventBridge schedule for the daily cleanup.

## Permissions (Phase 5)

`worker_access_policy` and `api_queue_policy` in `app/services/sqs_setup.py` are the
least-privilege IAM policies: the API may only send to the queues; the worker may receive,
delete, change visibility and send to its dead-letter queues, and call `bedrock:InvokeModel`
for Amazon Nova Lite only.
