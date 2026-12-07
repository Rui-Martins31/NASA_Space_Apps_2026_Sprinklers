FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
COPY spec/metricas_modis_viirs.csv /app/spec/metricas_modis_viirs.csv
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8080 BACKEND_DATA=postgres
WORKDIR /app/backend
COPY backend/requirements.txt ./
COPY backend/deploy/requirements.txt deploy/
RUN pip install --no-cache-dir -r deploy/requirements.txt
COPY backend/main.py ./
COPY backend/src/ src/
COPY backend/deploy/wsgi.py deploy/
COPY --from=frontend /app/frontend/dist /app/frontend/dist
CMD exec gunicorn --bind ":$PORT" --workers 1 --threads 8 --timeout 120 deploy.wsgi:app
