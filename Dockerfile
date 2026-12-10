FROM python:3.12-slim
WORKDIR /app
COPY story_core.py catalogue.json service.py ./
RUN useradd -r -u 10001 appuser
USER appuser
CMD ["python","service.py"]
