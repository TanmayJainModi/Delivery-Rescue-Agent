# Builds the website, then runs it and the API as one process
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.14-slim
WORKDIR /srv/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir --retries 10 --timeout 30 -r requirements.txt
COPY backend/app ./app
COPY --from=web /web/dist /srv/frontend/dist
RUN useradd --create-home app
USER app
# One process only: chats are kept in order, and the TMS limit is counted, in memory
CMD ["sh", "-c", "exec uvicorn app.asgi:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
