FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

WORKDIR /app

ENV UV_SYSTEM_PYTHON=1 \
    UV_COMPILE_BYTECODE=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# asyncpg 需要編譯
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# 先複製 pyproject.toml + lock（有 lock 時 Docker cache 才有意義）
COPY backend/pyproject.toml .
COPY backend/uv.lock* ./

# 安裝依賴（有 lock → frozen；無 lock → 正常 resolve）
RUN if [ -f uv.lock ]; then \
        uv sync --frozen --no-dev --no-install-project; \
    else \
        uv pip install --no-cache .; \
    fi

COPY backend/app ./app

# 有 lock 時補安裝 project 本身
RUN if [ -f uv.lock ]; then uv sync --frozen --no-dev; fi

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
