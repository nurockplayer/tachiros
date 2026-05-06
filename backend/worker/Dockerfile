FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

WORKDIR /app

ENV PYTHONUNBUFFERED=1

# fubon-neo / asyncpg 可能需要編譯
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY main.py fubon_adapter.py ./

# uv run 會自動讀 inline script metadata 並安裝依賴
CMD ["uv", "run", "main.py"]
