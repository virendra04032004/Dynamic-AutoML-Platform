FROM node:22-bookworm-slim AS web
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FORMA_DATA_DIR=/data \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PORT=10000
WORKDIR /app
COPY backend/requirements.txt backend/constraints-linux-py312.txt /tmp/
RUN test -s /etc/ssl/certs/ca-certificates.crt \
    && pip install --no-cache-dir -r /tmp/requirements.txt -c /tmp/constraints-linux-py312.txt \
    && useradd --system --uid 10001 --create-home forma \
    && mkdir /data && chown forma:forma /data
COPY backend/app /app/backend/app
COPY --from=web /build/dist /app/frontend/dist
USER forma
WORKDIR /app/backend
EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import os,urllib.request,urllib.parse; origin=os.getenv('FORMA_PUBLIC_ORIGIN') or os.getenv('RENDER_EXTERNAL_URL') or 'http://localhost'; req=urllib.request.Request('http://127.0.0.1:'+os.getenv('PORT','10000')+'/api/health',headers={'Host':urllib.parse.urlsplit(origin).netloc}); urllib.request.urlopen(req,timeout=3).close()"
CMD ["sh","-c","exec python -m uvicorn app.main:app --host 0.0.0.0 --port \"$PORT\" --workers 1 --no-proxy-headers --no-access-log"]
