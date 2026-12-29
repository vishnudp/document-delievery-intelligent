#!/usr/bin/env bash
# Shared copy of docgen for an ngrok link. Its own database copy and folders, port 8200,
# password login, secure cookies, no scheduled loops. Does not touch the dev servers (8000, 5173) or 8100.
# Usage: bash start.sh [--refresh]   (--refresh: copy the dev database and folders again first)
set -euo pipefail
SH=/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-share
BE=/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen/backend
FE=/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen/frontend
cd "$BE"
if [ "${1:-}" = "--refresh" ] || [ ! -f "$SH/docgen.db" ]; then
  .venv/bin/python - <<'EOF'
import sqlite3
src = sqlite3.connect("docgen.db"); dst = sqlite3.connect("/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-share/docgen.db")
src.backup(dst); dst.close(); src.close(); print("database copied")
EOF
  rm -rf "$SH/storage" "$SH/public_site"
  cp -r storage "$SH/storage"; cp -r public_site "$SH/public_site"; cp cache.db "$SH/cache.db"
fi
DATABASE_URL="sqlite:///$SH/docgen.db" STORAGE_DIR="$SH/storage" PUBLIC_SITE_DIR="$SH/public_site" CACHE_PATH="$SH/cache.db" \
FRONTEND_DIR="$FE/dist" AUTH_MODE=password COOKIE_SECURE=true RUN_LOOPS=false \
  nohup nice -n 10 .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8200 > "$SH/server.log" 2>&1 &
echo $! > "$SH/server.pid"
nohup ngrok http 8200 --log=stdout > "$SH/ngrok.log" 2>&1 &
echo $! > "$SH/ngrok.pid"
echo "started: app pid $(cat "$SH/server.pid"), ngrok pid $(cat "$SH/ngrok.pid")"
