#!/usr/bin/env bash
# First-time setup for self-hosted PictoHarbor on the family server (Linux PC).
# Safe to run again: it never overwrites an existing .env, garage.toml or any data.
set -euo pipefail
cd "$(dirname "$0")"

hex() { openssl rand -hex "$1"; }

if [[ ! -f .env ]]; then
  pg_password=$(hex 24)
  sed -e "s/^POSTGRES_PASSWORD=__GENERATED__/POSTGRES_PASSWORD=${pg_password}/" \
      -e "s/__POSTGRES_PASSWORD__/${pg_password}/" \
      -e "s/^AWS_ACCESS_KEY_ID=__GENERATED__/AWS_ACCESS_KEY_ID=GK$(hex 12)/" \
      -e "s/^AWS_SECRET_ACCESS_KEY=__GENERATED__/AWS_SECRET_ACCESS_KEY=$(hex 32)/" \
      env.example > .env
  chmod 600 .env
  echo "Created .env with new passwords and keys."
  echo "Now fill in COGNITO_USER_POOL_ID, COGNITO_APP_CLIENT_ID, TUNNEL_TOKEN and BACKUP_DIR in .env,"
  echo "then run ./setup.sh again."
  exit 0
fi

if [[ ! -f garage.toml ]]; then
  sed -e "s/__RPC_SECRET__/$(hex 32)/" \
      -e "s/__ADMIN_TOKEN__/$(openssl rand -base64 32 | tr -d '/+=')/" \
      -e "s/__METRICS_TOKEN__/$(openssl rand -base64 32 | tr -d '/+=')/" \
      garage.toml.template > garage.toml
  chmod 600 garage.toml
  echo "Created garage.toml."
fi

set -a; source .env; set +a
for required in COGNITO_USER_POOL_ID COGNITO_APP_CLIENT_ID TUNNEL_TOKEN BACKUP_DIR; do
  if [[ -z "${!required:-}" ]]; then echo "Please set ${required} in .env first."; exit 1; fi
done
if [[ ! -d "${BACKUP_DIR}" ]]; then
  echo "Backup folder ${BACKUP_DIR} doesn't exist. Mount the Synology share there first (see SELF_HOSTING.md)."
  exit 1
fi
mkdir -p "${DATA_DIR:-./data}"/{postgres,garage/meta,garage/data,ollama,elasticmq}

echo "Starting storage, queue, database and AI services..."
docker compose up -d db garage queue ollama
sleep 10

# The app key needs owner rights on its bucket to set CORS and the upload-cleanup rule.
docker compose exec -T garage /garage bucket allow --read --write --owner "${S3_BUCKET}" --key "${AWS_ACCESS_KEY_ID}"

echo "Downloading the AI model ${OLLAMA_MODEL} (several GB the first time)..."
docker compose exec -T ollama ollama pull "${OLLAMA_MODEL}"

echo "Building and starting PictoHarbor..."
docker compose up -d --build
sleep 10
docker compose exec -T api python -m scripts.configure_selfhosted
echo "PictoHarbor is running. Check: docker compose ps"
