# Self-hosting PictoHarbor (free)

PictoHarbor runs on the family's Linux PC using free, open-source software. Nothing is
billed each month except electricity. Sign-in stays on Amazon Cognito, which is free for up
to 10,000 monthly users.

| Part | Runs on | Software (licence) |
|---|---|---|
| Web app | GitHub Pages (`pictoharbor.pixelpeaktools.com`) | Built by `.github/workflows/pages.yml` |
| API and background worker | Linux PC, Docker | PictoHarbor |
| Database | Linux PC, Docker | PostgreSQL 16 (PostgreSQL licence) |
| Photo storage | Linux PC, Docker | Garage, S3-compatible (AGPL-3.0) |
| Job queue | Linux PC, Docker | ElasticMQ, SQS-compatible (Apache-2.0) |
| AI descriptions | Linux PC, Docker | Ollama (MIT) with Qwen2.5-VL 3B |
| Internet access | Cloudflare Tunnel (free) | cloudflared (Apache-2.0) |
| Sign-in | Amazon Cognito (free tier) | Managed by AWS |
| Nightly backups | Linux PC → Synology share | pg_dump + rclone (MIT) |

**Security model**
- No ports are opened on the router. The tunnel makes an outbound connection to Cloudflare,
  and only two addresses are published: `pictoharbor-api` (the API) and `pictoharbor-files`
  (photo uploads and views through 5- and 15-minute signed links).
- The Synology NAS is never reachable from the internet. The PC writes a one-way backup to it
  over the home network.
- Passwords and keys are generated on the PC by `setup.sh` and kept in `deploy/selfhost/.env`
  and `garage.toml` (never committed; both are in `.gitignore`).

> Use first-level names such as `pictoharbor-api.pixelpeaktools.com`. Cloudflare's free
> certificate covers only one level of subdomain, so `api.pictoharbor.pixelpeaktools.com`
> would show a certificate error.

## Before you start

You need: Docker Engine with the Compose plugin (install it on Ubuntu with Docker's official
steps: https://docs.docker.com/engine/install/ubuntu/, then run `sudo usermod -aG docker $USER`
and sign out and back in), about 10 GB free for the AI model, the Cloudflare
account that holds `pixelpeaktools.com`, and admin access to the Synology.

### 1. Synology: create the backup folder (DSM, in a web browser)

1. **Control Panel → File Services → NFS** tab: tick **Enable NFS**, then **Apply**.
2. **Control Panel → Shared Folder → Create**: name it `pictoharbor-backups`. Finish the wizard.
3. Select `pictoharbor-backups` → **Edit → NFS Permissions → Create**:
   - Hostname or IP: the Linux PC's home-network address
   - Privilege: **Read/Write**; Squash: **Map all users to admin**; Security: **sys**
   - **OK**, then **OK** again.

### 2. Linux PC: mount the backup folder (Terminal)

Replace `NAS_IP` with the Synology's home-network address:

```bash
sudo apt install -y nfs-common
sudo mkdir -p /mnt/yournas/pictoharbor-backups
echo "NAS_IP:/volume1/pictoharbor-backups /mnt/yournas/pictoharbor-backups nfs defaults,_netdev,nofail 0 0" | sudo tee -a /etc/fstab
sudo mount -a && ls /mnt/yournas/pictoharbor-backups
```

### 3. Cloudflare: create the tunnel (Cloudflare dashboard, in a web browser)

1. **Networking → Tunnels → Create Tunnel**. Name it `pictoharbor` and save.
2. Open the `pictoharbor` tunnel → **Routes** tab → **Add route → Published application**, twice:

   | Subdomain | Domain | Service URL |
   |---|---|---|
   | `pictoharbor-api` | `pixelpeaktools.com` | `http://api:8000` |
   | `pictoharbor-files` | `pixelpeaktools.com` | `http://garage:3900` |

   Cloudflare creates the DNS records for both names.
3. **Overview** tab → **Tunnel token** box (right side): click it to copy the token. You'll paste
   it into `.env` as `TUNNEL_TOKEN`. Treat it like a password.

The tunnel shows **Inactive** until PictoHarbor starts on the PC, then **Healthy**.

### 4. Amazon Cognito: production sign-in (AWS Console, or ask Claude to create it)

The family uses a separate production login pool; `pictoharbor-dev` stays for testing.
It needs a public app client (no secret) with:
- Callback URL: `https://pictoharbor.pixelpeaktools.com/auth/callback`
- Sign-out URL: `https://pictoharbor.pixelpeaktools.com/`
- Self-sign-up turned off (invite-only) and a `pictoharbor-admins` group.

Write down the **User pool ID**, **App client ID** and **Cognito domain**.

## Install (Linux PC, Terminal)

```bash
git clone https://github.com/KabobSaget/pictoharbor.git ~/pictoharbor
cd ~/pictoharbor/deploy/selfhost
./setup.sh
```

The first run creates `.env` with new passwords and stops. Open it (`nano .env`) and fill in
`COGNITO_USER_POOL_ID`, `COGNITO_APP_CLIENT_ID` and `TUNNEL_TOKEN`, then run `./setup.sh`
again. It starts everything, downloads the AI model (about 3 GB), gives the app key owner
rights on its bucket, and checks storage, queues and AI. Each check prints `OK` or `FIX`.

## Publish the web app (GitHub website)

1. Repository **Settings → Pages → Build and deployment → Source: GitHub Actions**.
   Under **Custom domain**, enter `pictoharbor.pixelpeaktools.com` and **Save**.
2. Repository **Settings → Secrets and variables → Actions → Variables → New repository variable**,
   one for each (these are public identifiers, not secrets; giscus comments need no variables):

   | Name | Value |
   |---|---|
   | `VITE_API_BASE_URL` | `https://pictoharbor-api.pixelpeaktools.com` |
   | `VITE_FILES_ORIGIN` | `https://pictoharbor-files.pixelpeaktools.com` |
   | `VITE_COGNITO_AUTHORITY` | `https://cognito-idp.us-west-2.amazonaws.com/<User pool ID>` |
   | `VITE_COGNITO_CLIENT_ID` | the App client ID |
   | `VITE_COGNITO_DOMAIN` | the Cognito domain, starting with `https://` |
   | `VITE_REDIRECT_URI` | `https://pictoharbor.pixelpeaktools.com/auth/callback` |
   | `VITE_LOGOUT_URI` | `https://pictoharbor.pixelpeaktools.com/` |

3. **Cloudflare dashboard → pixelpeaktools.com → DNS → Add record**: type **CNAME**, name
   `pictoharbor`, target `kabobsaget.github.io`, proxy status **DNS only** (grey cloud), so
   GitHub can issue the site's certificate.
4. Merge `feature/production-foundation` into `main` (the Pages workflow runs from `main`). It
   then runs by itself; to run it again later: **Actions → Deploy web app to GitHub Pages → Run workflow**. Then tick
   **Enforce HTTPS** under **Settings → Pages** once it's offered.

## Everyday use (Linux PC, Terminal, in `~/pictoharbor/deploy/selfhost`)

| Task | Command |
|---|---|
| See what's running | `docker compose ps` |
| Follow logs | `docker compose logs -f api worker` |
| Update PictoHarbor | `git pull && docker compose up -d --build` |
| Run a backup now | `docker compose exec backup backup.sh` |
| Faster AI model | set `OLLAMA_MODEL=moondream` in `.env`, run `docker compose exec ollama ollama pull moondream`, then `docker compose up -d worker` |
| Stop everything | `docker compose down` (data is kept in `./data`) |

The PC must stay on for the family to use PictoHarbor. In **Settings → Power** on Ubuntu, set
**Automatic suspend** to **Off**.

## Backups and restore

Every night at 3 a.m. (`BACKUP_HOUR`) the `backup` service writes to the Synology share:

- `db/pictoharbor-YYYY-MM-DD.dump`: the database, kept 30 days
- `photos/current/`: an exact copy of photo storage
- `photos/deleted/YYYY-MM-DD/`: files deleted or replaced that day, kept 30 days (the same
  30-day safety window as "Delete forever")

To restore a database dump (Terminal):

```bash
docker compose stop api worker
docker compose exec -T db pg_restore -U pictoharbor -d pictoharbor --clean --if-exists < /mnt/yournas/pictoharbor-backups/db/pictoharbor-YYYY-MM-DD.dump
docker compose start api worker
```

Photos are restored by copying `photos/current/` back into Garage with rclone; see
[RUNBOOK.md](RUNBOOK.md).

## Differences from Amazon S3 and SQS

| Feature | AWS | Self-hosted |
|---|---|---|
| Per-part upload checksum | Signed into each link | Not available in Garage; the API still checks every finished file's SHA-256 before accepting it |
| Encryption at rest | SSE-S3 | Not in Garage; protect the PC with full-disk encryption if it could be stolen |
| Deleted-file safety copy | S3 versioning, 30 days | Nightly backup keeps deleted files 30 days |
| Storage classes | Intelligent-Tiering | Not needed on your own disk |
| Queue | Amazon SQS | ElasticMQ, same API, saved to disk; the API also re-sends any lost job after 15 minutes |

Moving to AWS later needs only different settings in `.env`; the app code supports both.
