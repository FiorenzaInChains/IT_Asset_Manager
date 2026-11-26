# backend/Dockerfile
# Build multi-stage:
# - target 'dev': include pytest e ruff per sviluppo e test locali in Docker Compose
# - stage finale 'prod': immagine leggera e auto-contenuta (backend + frontend) pronta per MicroK8s

# =====================================================================
# STAGE 1: BASE (Python 3.13 + dipendenze di produzione + codice app)
# =====================================================================
FROM python:3.13-slim AS base

# Evita la scrittura di file .pyc e invia subito i log su stdout/stderr (fondamentale in K8s)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Installa le dipendenze di sistema necessarie per i driver MySQL
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    default-libmysqlclient-dev \
    pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Copia ed installa i soli requisiti Python di produzione
COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r /app/requirements.txt

# Copia sia il backend che il frontend dentro l'immagine,
# così il container funziona su MicroK8s senza dover montare volumi locali
COPY backend/ /app/
COPY frontend/ /frontend/

# Espone la porta dell'applicazione
EXPOSE 5000

# Comando di avvio predefinito in produzione con Gunicorn (1 worker, 4 thread per coerenza rate limit)
CMD ["gunicorn", "-w", "1", "--threads", "4", "-b", "0.0.0.0:5000", "app:app"]


# =====================================================================
# STAGE 2: DEV (usato da docker-compose.yaml per test e lint in locale)
# =====================================================================
FROM base AS dev

# Installa pytest e ruff solo nell'ambiente di sviluppo
COPY backend/requirements-dev.txt /app/requirements-dev.txt
RUN pip install --no-cache-dir -r /app/requirements-dev.txt


# =====================================================================
# STAGE 3: PROD (stage finale predefinito per registry e MicroK8s)
# =====================================================================
FROM base AS prod

# Crea un utente non-root dedicato per eseguire il server applicativo con privilegi minimi
RUN useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app /frontend

USER appuser