# Project Notes

## Milestone status

- M0 — Setup: complete.
- M1 — Core API: complete and squash-merged into `master`.
- M2 — Dockerize: complete and verified with Docker Compose on `master`.
- M3 — Redis cache: implementation complete and verified with Docker Compose on `m3-redis-cache`; commit and merge are pending.
- M4 and later: not started here.

## Decisions

- M1 uses synchronous SQLAlchemy 2.0 and SQLite through `DATABASE_URL`.
- Alembic manages the schema. The `links` table has a nullable `user_id`, an `is_active` flag, nullable `expires_at`, and a unique index on `short_code`.
- M1 has no authentication or ownership checks; `user_id` remains nullable. Authentication is deferred to M4.
- `.env` is loaded from the repository root with `python-dotenv` only when `DATABASE_URL` is not already set in the process environment. The process environment takes precedence. Keep `.env` local and untracked; `.env.example` contains placeholders.
- Short codes are seven random base62 characters generated with `secrets`. The service checks for collisions and retries at most five times. A database unique-index race is rolled back and retried; unrelated integrity errors are re-raised.
- Link creation accepts valid HTTP and HTTPS URLs with a host, up to 2048 characters.
- Redirects are HTTP 302, and the target comes only from the URL stored for the short code.
- Unknown, inactive, malformed-code, and expired links return HTTP 404.
- Expiration values represent UTC instants. SQLite may return a naive datetime, which is interpreted as UTC; timezone-aware datetimes are normalized to UTC before comparison. PostgreSQL-aware values are therefore compared as UTC instants as well.
- `/health` returns HTTP 200. FastAPI's `/docs` routes and `/health` and `/links` are registered before the catch-all short-code redirect route.
- Tests use isolated temporary SQLite files and do not use `dev.db`.
- Application and development dependencies are pinned in `requirements.txt` and `requirements-dev.txt`.
- The project virtual environment uses Python 3.12.10. On this machine, Device Guard / Application Control blocks `.exe` launchers and the coverage C tracer; use `.\.venv\Scripts\python.exe -m <tool>`. The expected coverage C-tracer warning is harmless; coverage runs with the Python tracer.
- M2 switches the database to PostgreSQL by changing configuration; do not add PostgreSQL, Redis, Docker, Nginx, authentication, or frontend work to M1.

## M2 — Dockerize

The app image uses Python 3.12 slim and runs as an unprivileged user. Compose starts the app and PostgreSQL 16, persists PostgreSQL in a named volume, waits for the database healthcheck, and applies Alembic migrations before starting Uvicorn. `DATABASE_URL` is supplied by the environment. `.env.example` contains placeholders only; never commit the local `.env`.

Prepare local values in `cmd`:

```cmd
cd /d "D:\mahesh official\project FFFF"
if not exist .env copy .env.example .env
notepad .env
```

Set a local PostgreSQL password and make sure it matches the password portion of `DATABASE_URL`. Keep the password URL-safe or percent-encode special characters. The database host in `DATABASE_URL` must be `db` from inside the Compose network. Host port `5432` is used by default; if it is already occupied, set `POSTGRES_HOST_PORT=5433` in `.env` (the internal database port remains `5432`).

Check Docker Desktop and Compose:

```cmd
docker version
docker compose version
docker info
```

Validate Compose and start/build both services:

```cmd
cd /d "D:\mahesh official\project FFFF"
docker compose config
docker compose up --build
```

The app waits until PostgreSQL reports healthy, then runs `python -m alembic upgrade head` before serving on port 8000. While Compose is running, verify health at `http://127.0.0.1:8000/health` and create/redirect links through `http://127.0.0.1:8000/docs`.

Confirm the applied migration and unique short-code index:

```cmd
docker compose exec db psql -U url_shortener -d url_shortener -c "SELECT version_num FROM alembic_version;"
docker compose exec db psql -U url_shortener -d url_shortener -c "SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'links';"
```

Stop containers without deleting the database volume:

```cmd
docker compose down
```

Do not use `docker compose down -v`; the named volume preserves PostgreSQL data between runs.

## M3 — Redis cache

Compose adds Redis 7 with a healthcheck; the app waits for both PostgreSQL and Redis to report healthy. The redirect path uses cache-aside with `REDIS_URL`, `REDIS_TIMEOUT_SECONDS`, `REDIRECT_CACHE_TTL_SECONDS` (default 300), and `NEGATIVE_CACHE_TTL_SECONDS` (default 30). Cache hit/miss counters are maintained in code for future metrics and logged at INFO level. Redis read/write/invalidation failures are logged and do not prevent database-backed redirects. Active-link cache entries are capped at the link's remaining lifetime; cached expired/inactive entries are rejected. Deleting a link deactivates it in the database and invalidates its cache key. Creating a link also removes any cached negative result for its new code.

The tests use a fake Redis client and per-test SQLite databases; they do not require a Redis server and do not use `dev.db`.

Build and run all services:

```cmd
cd /d "D:\mahesh official\project FFFF"
docker compose config
docker compose up --build
```

In another terminal, create a link through `/docs`, request its redirect once to populate the cache and again to confirm a cache hit. `docker compose logs app` shows cache hit/miss counters (the first request logs a miss and the second a hit). For continuous logs:

```cmd
docker compose logs --follow app
```

To inspect Redis keys:

```cmd
docker compose exec redis redis-cli KEYS "url_shortener:redirect:*"
```

Stop containers while preserving both database and cache data volumes:

```cmd
docker compose down
```

## Environment setup (`cmd`)

Run commands from the repository root:

```cmd
cd /d "D:\mahesh official\project FFFF"
if not exist .env copy .env.example .env
```

Set `DATABASE_URL=sqlite:///./dev.db` in `.env` for M1 local development. `.env` is ignored by Git; never commit it. The committed `.env.example` is a safe template.

## Install dependencies

```cmd
cd /d "D:\mahesh official\project FFFF"
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

## Migrate the database

```cmd
cd /d "D:\mahesh official\project FFFF"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
```

The current revision should be `001_create_links`. The migration creates the unique `ix_links_short_code` index.

## Run the API and try it in `/docs`

Start the development server:

```cmd
cd /d "D:\mahesh official\project FFFF"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` in a browser. Use `POST /links` with a JSON body such as:

```json
{
  "original_url": "https://example.com/a-page"
}
```

The endpoint should return HTTP 201 and a seven-character `short_code` with its `short_url`. Use `GET /{short_code}` in the docs or open the returned short URL to verify the HTTP 302 redirect. `GET /health` should return HTTP 200.

## Run tests and lint

```cmd
cd /d "D:\mahesh official\project FFFF"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

The suite covers create validation, short-code format and collision retry, duplicate-code integrity races and retry exhaustion, redirects and stored redirect targets, inactive and expired links, malformed codes, `/health`, and `/docs`. The coverage target is approximately 80% with no hard threshold. On this machine pytest-cov reports the expected Application Control warning when the coverage C tracer cannot load.
