# The app for signed-in people: the API and the screens on one address (port 8000).
#   docker build -f deploy/Dockerfile -t docgen .        run in the folder above this one
FROM node:22-bookworm-slim AS web
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json frontend/.puppeteerrc.cjs ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build && npm run build:docs

FROM node:22-bookworm-slim
# Chromium and the Mermaid CLI draw the diagrams in step 14
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates curl chromium fonts-dejavu \
 && rm -rf /var/lib/apt/lists/* \
 && PUPPETEER_SKIP_DOWNLOAD=true npm install -g --no-audit --no-fund @mermaid-js/mermaid-cli@11.17.1 puppeteer@24.43.1
# Only with --build-arg WITH_ROVO=true: Atlassian's command line tool, which Rovo needs. README, "Writing with Rovo"
ARG WITH_ROVO=false
RUN if [ "$WITH_ROVO" = true ]; then \
      curl -fsSL "https://acli.atlassian.com/linux/latest/acli_linux_$(dpkg --print-architecture)/acli" -o /usr/local/bin/acli && chmod 755 /usr/local/bin/acli; fi
WORKDIR /app/backend
COPY backend/requirements.txt backend/requirements-ocr.txt backend/requirements-postgres.txt ./
RUN python3 -m venv /venv && /venv/bin/pip install --no-cache-dir -r requirements.txt
# Reading scanned PDF files and images. --build-arg WITH_OCR=false leaves it out (about 500 MB less)
ARG WITH_OCR=true
RUN if [ "$WITH_OCR" = true ]; then /venv/bin/pip install --no-cache-dir -r requirements-ocr.txt; fi
# PostgreSQL instead of SQLite: --build-arg WITH_POSTGRES=true
ARG WITH_POSTGRES=false
RUN if [ "$WITH_POSTGRES" = true ]; then /venv/bin/pip install --no-cache-dir -r requirements-postgres.txt; fi
COPY backend/ ./
# the languages are part of the image, so the server needs no internet for them
ENV OCR_MODELS_DIR=/app/ocr-models OCR_LANGUAGES=en,hi
RUN if [ "$WITH_OCR" = true ]; then mkdir -p /app/ocr-models && /venv/bin/python -m app.ocr_setup; fi
COPY playwright/package.json playwright/package-lock.json /app/playwright/
RUN cd /app/playwright && PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm ci --no-audit --no-fund
COPY --from=web /src/dist /app/frontend/dist
COPY --from=web /src/dist-docs /app/frontend/dist-docs
RUN echo '{"args": ["--no-sandbox"]}' > /app/puppeteer.json && mkdir -p /data /public && chown node:node /data /public
# HOME: where Chromium and the Rovo tool keep their files, for any user number
ENV PATH=/venv/bin:$PATH HOME=/data PYTHONUNBUFFERED=1 AUTH_MODE=password \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium \
    DATABASE_URL=sqlite:////data/docgen.db CACHE_PATH=/data/cache.db STORAGE_DIR=/data/storage PUBLIC_SITE_DIR=/public \
    FRONTEND_DIR=/app/frontend/dist MERMAID_PUPPETEER_CONFIG=/app/puppeteer.json \
    PLAYWRIGHT_NO_SANDBOX=true PLAYWRIGHT_SIGN_INS=/data/playwright-sign-ins SECRETS_KEY_FILE=/data/secrets.key
USER node
VOLUME ["/data", "/public"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD curl -fs http://localhost:8000/api/health || exit 1
# One process: steps run inside it
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "3"]
