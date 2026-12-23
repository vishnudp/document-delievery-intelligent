#!/bin/sh
# Start Langfuse on this computer. The first time, this makes every password and key and keeps them in .env beside this file.
# Stop it with:  docker compose -f compose.yaml stop     Its data stays.
set -eu
cd "$(dirname "$0")"
if ! docker compose version > /dev/null 2>&1; then
  echo "Docker is here without its \"compose\" part. Install it first, on Ubuntu: sudo apt install docker-compose-v2   (with Docker's own packages: docker-compose-plugin)" >&2
  exit 1
fi
if [ ! -f .env ]; then
  umask 077
  {
    for k in SALT NEXTAUTH_SECRET POSTGRES_PASSWORD CLICKHOUSE_PASSWORD REDIS_AUTH MINIO_ROOT_PASSWORD; do echo "$k=$(openssl rand -hex 24)"; done
    echo "ENCRYPTION_KEY=$(openssl rand -hex 32)"
    echo "LANGFUSE_PROJECT_ID=docgen"
    echo "LANGFUSE_PUBLIC_KEY=pk-lf-$(openssl rand -hex 16)"
    echo "LANGFUSE_SECRET_KEY=sk-lf-$(openssl rand -hex 24)"
    echo "LANGFUSE_USER=admin@docgen.local"
    echo "LANGFUSE_PASSWORD=$(openssl rand -hex 10)"
    echo "LANGFUSE_PORT=${LANGFUSE_PORT:-3000}"
  } > .env
fi
docker compose -f compose.yaml up -d
port=$(sed -n 's/^LANGFUSE_PORT=//p' .env)
cat <<TEXT

Langfuse starts at http://localhost:$port. The first start takes a few minutes.
Sign in with LANGFUSE_USER and LANGFUSE_PASSWORD from $(pwd)/.env

To connect the app, put these lines in backend/.env while no step is running (saving that file restarts the backend):
  LANGFUSE_HOST=http://localhost:$port
  LANGFUSE_PROJECT_ID=docgen
  LANGFUSE_SECRET_KEY=   the value from $(pwd)/.env
TEXT
