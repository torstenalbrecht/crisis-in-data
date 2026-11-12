# Assets (Schriften, Leaflet, Laenderumrisse) aus npm bauen -- keine Binaerdateien im Repo
FROM node:22-alpine AS assets
WORKDIR /assets
COPY assets/package.json assets/build.mjs ./
RUN npm install --no-audit --no-fund && node build.mjs

FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 build-essential libpq-dev \
    # Playwright-Abhaengigkeiten fuer Headless-Chromium
    libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libcups2 \
    libdrm2 libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 \
    libxrandr2 libgbm1 libasound2 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    playwright install chromium --with-deps 2>/dev/null || \
    python -m playwright install chromium

COPY app app
COPY --from=assets /app/static/vendor app/static/vendor
COPY tests tests
COPY migrations migrations
COPY scripts scripts
COPY alembic.ini .
# PNGs fuer Plattformen ohne SVG-Unterstuetzung (Vorschau beim Teilen, iPhone-Symbol)
RUN python scripts/render_images.py || echo "WARNUNG: PNG-Bilder nicht erzeugt (og-image.png, apple-touch-icon.png)"
