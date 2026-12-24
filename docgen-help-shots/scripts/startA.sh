#!/bin/bash
# Test server A for help pictures (port 8021). Throwaway DB in /home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/srv.
S=/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/srv
cd /home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen/backend
DEMO_PASSWORD=Demo-pass-2026 PUBLIC_SITE_DIR=$S/site STORAGE_DIR=$S/storage DATABASE_URL=sqlite:///$S/demo.db CACHE_PATH=$S/cache.db \
LLM_CONFIG_PATH=/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/srvB/llm_config.yaml AUTH_MODE=password USE_MOCK_INTEGRATIONS=true PLAYWRIGHT_SIGN_INS=$S/sign-ins \
nohup .venv/bin/python -m uvicorn app.main:app --port 8021 > $S/server.log 2>&1 &
echo $! > $S/pid
