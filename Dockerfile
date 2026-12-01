# ─── Certivane Backend Dockerfile ───
FROM python:3.12-slim

WORKDIR /app

# System dependencies for PyMuPDF and psycopg2
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY config/ ./config/
COPY app/ ./app/
COPY db/ ./db/

# Create data directory
RUN mkdir -p /data/orgs

EXPOSE 8000

# ponytail: Shell entrypoint lets us conditionally add --ssl-* flags from env vars
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port 8000 ${SSL_CERTFILE:+--ssl-certfile $SSL_CERTFILE} ${SSL_KEYFILE:+--ssl-keyfile $SSL_KEYFILE}"]
