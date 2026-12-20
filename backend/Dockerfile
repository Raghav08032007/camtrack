FROM python:3.11-slim

WORKDIR /app

# Install system dependencies for OpenCV & FFmpeg
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY edge_core /app/edge_core
COPY backend /app/backend
COPY features.yaml /app/features.yaml
COPY migrations /app/migrations
COPY edge-agent /app/edge-agent
COPY vertical_models /app/vertical_models

ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

EXPOSE 5000

CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "1", "--threads", "4", "backend.wsgi:app"]
