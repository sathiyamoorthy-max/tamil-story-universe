FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-noto-core poppler-utils && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chmod=0644 *.py catalogue.json miniapp.html website.html website.js ./
RUN useradd -r -u 10001 appuser && mkdir -p /data/media /data/inbox /data/backups && chown -R 10001 /data
USER appuser
ENV STORY_DB=/data/store.db MEDIA_ROOT=/data/media PYTHONUNBUFFERED=1
CMD ["gunicorn","--bind","0.0.0.0:8091","--workers","2","--threads","4","--timeout","120","app:app"]
