FROM python:3.13-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY ai-engine/ /app/ai-engine/

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -e /app/ai-engine

WORKDIR /app/ai-engine

CMD ["python", "-m", "ai_engine.workers.outbox_worker"]
