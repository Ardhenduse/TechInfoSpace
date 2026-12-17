FROM python:3.13-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends curl build-essential && rm -rf /var/lib/apt/lists/*

COPY ai-engine/ /app/ai-engine/
COPY backend/ /app/backend/

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -e /app/ai-engine && \
    pip install --no-cache-dir -e /app/backend

WORKDIR /app/backend

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
