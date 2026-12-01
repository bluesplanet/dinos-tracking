# Dinos Tracking : image tout-en-un (site + API REST + relevés Instagram).
# Construire : docker compose build      Lancer : docker compose up -d      (voir DEPLOIEMENT.md)

# 1. L'interface (React) -> frontend/dist
FROM node:22-slim AS interface
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# L'Application ID Discord est public : il est intégré dans le site au moment de la construction
ARG VITE_DISCORD_CLIENT_ID
ENV VITE_DISCORD_CLIENT_ID=$VITE_DISCORD_CLIENT_ID VITE_CONFIG_NATIVE_IGNORE_WARNING=true
RUN npm run build

# 2. Le backend (FastAPI) + Chromium pour la connexion des relecteurs
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright TZ=Europe/Paris
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt \
 && python -m playwright install --with-deps chromium
# Utilisateur sans droits : le site (et Chromium) ne tournent pas en root
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin tracking
COPY --chown=tracking:tracking backend/ backend/
COPY --from=interface --chown=tracking:tracking /src/frontend/dist frontend/dist
# Sessions et profils des relecteurs : gardés dans un volume (voir docker-compose.yml)
RUN mkdir -p backend/App/Core/sessions backend/App/Core/navigateur_profils \
 && chown -R tracking:tracking /app /ms-playwright
USER tracking
WORKDIR /app/backend/App
EXPOSE 8020
# --proxy-headers : l'adresse IP réelle des appels arrive par Caddy, et seulement par lui (adresse fixe, docker-compose.yml)
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8020", "--proxy-headers", "--forwarded-allow-ips", "172.29.0.10"]
