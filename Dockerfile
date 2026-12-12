FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
# A reviewed offline build may stage compatible wheels in the ignored wheelhouse.
ARG TSU_OFFLINE_WHEELS=false
RUN --mount=type=bind,target=/source,readonly \
    if [ "$TSU_OFFLINE_WHEELS" = "true" ]; then pip install --no-cache-dir --no-index --find-links=/source/wheelhouse -r requirements.txt; \
    else pip install --no-cache-dir -r requirements.txt; fi
COPY --chmod=0644 *.py catalogue.json miniapp.html website.html website.js commerce.js ./
RUN useradd -r -u 10001 appuser && mkdir -p /data/media /data/inbox /data/backups && chown -R 10001 /data
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-noto-core poppler-utils && rm -rf /var/lib/apt/lists/*
USER appuser
ENV STORY_DB=/data/store.db MEDIA_ROOT=/data/media PYTHONUNBUFFERED=1
CMD ["gunicorn","--bind","0.0.0.0:8091","--workers","2","--threads","4","--timeout","120","app:app"]
