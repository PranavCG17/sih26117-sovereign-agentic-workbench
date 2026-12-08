FROM node:22-alpine AS frontend-build
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEPLOYMENT_MODE=on_premise
WORKDIR /app
RUN addgroup --system workbench && adduser --system --ingroup workbench workbench
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=workbench:workbench . .
COPY --from=frontend-build --chown=workbench:workbench /frontend/dist /app/frontend/dist
RUN mkdir -p /app/storage && chown workbench:workbench /app/storage && chmod 750 /app/storage
USER workbench
EXPOSE 7860 8000 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
  CMD python -c "import os,urllib.request; port=os.getenv('PORT','7860'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/v1/system/status', timeout=5).read()" || exit 1
CMD ["sh", "-c", "uvicorn api_server:app --host 0.0.0.0 --port ${PORT:-7860}"]
