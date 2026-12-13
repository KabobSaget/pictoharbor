# Runbook: when something goes wrong

All commands run in **Terminal on the Linux PC**, in `~/pictoharbor/deploy/selfhost`.
Start with `docker compose ps`: every service should be `running` (or `healthy`).

| What you see | Likely cause | What to do |
|---|---|---|
| The app says it can't reach the server | The PC is off or asleep, or the tunnel is down | Wake the PC; `docker compose logs --tail 50 tunnel`; `docker compose up -d` |
| Sign-in loops back to the start | Cognito callback URL or `VITE_*` variables don't match | Check the Cognito app client's callback URL and the GitHub repository variables (SELF_HOSTING.md) |
| Uploads fail at 0% | The `pictoharbor-files` route or CORS | `docker compose exec api python -m scripts.configure_selfhosted` (re-applies CORS) and check the tunnel's routes (Cloudflare → Networking → Tunnels → pictoharbor → Routes) |
| Photos stay on "Processing" | Worker stopped, or AI is slow | `docker compose logs --tail 50 worker`; `docker compose up -d worker`. Each photo can take a minute on this PC |
| "Processing failed" with `ModelNotPulled` | The AI model isn't downloaded | `docker compose exec ollama ollama pull qwen2.5vl:3b`, then press **Retry** on the photo |
| "Processing failed" with `ReadTimeout` | The AI took longer than 4 minutes | Raise `OLLAMA_TIMEOUT_SECONDS` in `.env` or switch to `moondream`; `docker compose up -d worker`; press **Retry** |
| Admin panel shows dead-letter messages | A job failed 5 deliveries in a row | Read `recent_failures` in the panel, fix the cause, then press **Retry** on those photos |
| Backups missing on the Synology | The NAS share isn't mounted | `mount | grep pictoharbor-backups`; `sudo mount -a`; `docker compose restart backup`; run one now: `docker compose exec backup backup.sh` |
| Disk filling up | Photos and the AI model share the PC's disk | `df -h /`; `docker system prune` removes old build images (not your data) |

## Restore photos from the Synology

Only if Garage's data is lost. This copies files back without deleting anything:

```bash
docker compose run --rm --entrypoint sh backup -c \
  'export RCLONE_CONFIG_GARAGE_TYPE=s3 RCLONE_CONFIG_GARAGE_PROVIDER=Other \
   RCLONE_CONFIG_GARAGE_ENDPOINT=$S3_ENDPOINT_URL RCLONE_CONFIG_GARAGE_REGION=$AWS_REGION \
   RCLONE_CONFIG_GARAGE_ACCESS_KEY_ID=$AWS_ACCESS_KEY_ID RCLONE_CONFIG_GARAGE_SECRET_ACCESS_KEY=$AWS_SECRET_ACCESS_KEY \
   RCLONE_CONFIG_GARAGE_FORCE_PATH_STYLE=true; rclone copy /backup/photos/current "garage:$S3_BUCKET" --checksum'
```

Then restore the database from the same night (SELF_HOSTING.md, "Backups and restore") so
the photo records match the files.

## Rotate a leaked password or key

1. Stop the app: `docker compose down`.
2. Edit `.env`: replace the leaked value (`openssl rand -hex 32` makes a new one). For the
   database password, change it in both `POSTGRES_PASSWORD` and `DATABASE_URL`, then run
   `docker compose up -d db && docker compose exec db psql -U pictoharbor -c "ALTER USER pictoharbor PASSWORD 'NEW'"`.
3. For the Cloudflare token: **Cloudflare dashboard → Networking → Tunnels → pictoharbor →
   Tunnel token → Rotate token**, and paste the new one into `.env`.
4. Start again: `docker compose up -d`.
