#!/bin/bash
# Test server B for the pipeline pictures (port 8022). Throwaway DB in /home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/srvB.
S=/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-help-shots/srvB
cd /home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen/backend
PUBLIC_SITE_DIR=$S/site STORAGE_DIR=$S/storage DATABASE_URL=sqlite:///$S/demo.db CACHE_PATH=$S/cache.db \
LLM_CONFIG_PATH=$S/llm_config.yaml AUTH_MODE=password USE_MOCK_INTEGRATIONS=true PLAYWRIGHT_SIGN_INS=$S/sign-ins PLAYWRIGHT_PRIVATE_HOSTS=localhost \
nohup .venv/bin/python -m uvicorn app.main:app --port 8022 > $S/server.log 2>&1 &
echo $! > $S/pid
