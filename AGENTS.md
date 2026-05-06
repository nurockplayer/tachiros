# AGENTS.md

## Project

Tachiros is a personal market dashboard with a FastAPI backend, a Next.js frontend,
TimescaleDB, Redis, and a Python kline worker.

## Working Rules

- Keep changes small and scoped to the task at hand.
- Do not commit secrets, broker credentials, certificates, or generated local env files.
- Do not delete Docker volumes or database data unless the user explicitly asks.
- Prefer `rg` for searching and `uv` / `pnpm` for the existing toolchains.
- Preserve the current FastAPI, Next.js, Docker Compose, and TimescaleDB structure unless
  a requested change requires otherwise.

## Local Startup

- Copy `.env.example` to `.env` before a real run, then fill only local credentials there.
- Create `certs/` locally if using Docker Compose; place `certs/fubon.pfx` there only when
  using Fubon credentials.
- Start the stack with `docker compose up -d --build`.
- Main URLs:
  - Frontend: `http://localhost:3000`
  - Backend docs: `http://localhost:8000/docs`
  - Health check: `http://localhost:8000/health`

## Services

- `timescaledb`: PostgreSQL/TimescaleDB storage initialized by `backend/init.sql`.
- `redis`: cache and Pub/Sub for realtime kline updates.
- `backend`: FastAPI app from `backend/app`.
- `kline_worker`: realtime and historical kline ingestion from Fubon or Fugle.
- `frontend`: Next.js dashboard from `frontend`.

## Notes

- Frontend browser calls use `NEXT_PUBLIC_API_URL`, currently built as
  `http://localhost:8000` in Docker Compose.
- Backend and worker use container-network URLs for `DATABASE_URL` and `REDIS_URL`.
- With no valid `FUGLE_API_KEY` and no Fubon certificate, the stack can still build and the
  API can run, but realtime market data ingestion is expected to be unavailable.
- Do not commit Fubon Neo SDK wheel files (`fubon_neo-*.whl`) to git.
- Future production deployment should use CI-built Docker images: CI downloads the official
  Linux Fubon Neo wheel, verifies its checksum, installs it during the worker image build,
  and pushes the image to a registry.
- Production servers should pull the prebuilt worker image instead of relying on manually
  copied `.whl` files.
- See `docs/DEPLOYMENT.md` for deployment notes.
