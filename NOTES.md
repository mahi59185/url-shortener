# Project Notes

## Milestone status

- M0 — Setup: complete.
- M1 — Core API: complete and squash-merged into `master`.
- M2 — Dockerize: complete and verified with Docker Compose on `master`.
- M3 — Redis cache: complete, squash-merged into `master`, and verified with Docker Compose.
- M4 — Auth and security: complete and tagged `m4-complete`.
- M5 — Nginx and replicas: complete and tagged `m5-complete`.
- M6 — Analytics: complete and tagged m6-complete.
- M7 — Observability: complete and tagged m7-complete.
- M8 — Load testing: complete.
- M9 — CI/CD: complete, pushed to `origin/master`, CI green, and tagged `m9-complete`.
- M10 — Kubernetes: skipped for now.
- M11 — Polish: documentation and screenshots complete.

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

The app image uses Python 3.12 slim and runs as an unprivileged user. Compose starts the app and PostgreSQL 16, persists PostgreSQL in a named volume, waits for the database healthcheck, and applies Alembic migrations before serving requests. Since M5, a one-shot `migrate` service applies migrations before app replicas start. `DATABASE_URL` is supplied by the environment. `.env.example` contains placeholders only; never commit the local `.env`.

Prepare local values in `cmd`:

```cmd
cd /d "D:\mahesh official\project FFFF"
if not exist .env copy .env.example .env
notepad .env
```

Set a local PostgreSQL password and make sure it matches the password portion of `DATABASE_URL`. Keep the password URL-safe or percent-encode special characters. The database host in `DATABASE_URL` must be `db` from inside the Compose network. Since M5, PostgreSQL is not published to the host; use `docker compose exec db psql ...` for database administration. Only Nginx is host-published.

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

The one-shot `migrate` service waits until PostgreSQL reports healthy and runs `python -m alembic upgrade head`; app replicas start only after that succeeds. Nginx publishes the app on port 8000. While Compose is running, verify health at `http://127.0.0.1:8000/health` and use `http://127.0.0.1:8000/docs`.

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

The current revision is `003_clicks`. Migrations create the unique `ix_links_short_code` index and the M6 click analytics table/index.

## M4 — Auth and security

Signup and login normalize email addresses by trimming whitespace and lowercasing, validate a basic email format, and require passwords of at least 12 characters. Passwords are hashed with Argon2id through pinned `argon2-cffi`; hashes and raw passwords are never included in API responses or application logs. Duplicate signup returns 409. Unknown-email and wrong-password login failures share the same 401 response.

JWTs are signed with PyJWT and include `sub`, `iat`, and `exp`. `JWT_SECRET` and `JWT_ALGORITHM` are read only from the environment; the secret has no application default. The example uses `HS256` and a 30-minute default expiry, configurable with `JWT_EXPIRE_MINUTES`. Put a locally generated secret in the ignored `.env`; do not commit it.

The `002_users_auth` Alembic migration creates `users` with a unique email and adds the named foreign key from `links.user_id` to `users.id`. By approval, `links.user_id` remains nullable to preserve pre-M4 legacy rows that have no known owner; new API-created links always receive the authenticated user's ID. Legacy unowned links remain publicly redirectable but do not appear in an authenticated user's list and cannot be deleted through the owner-only endpoint. The SQLite migration test covers upgrade, preserving legacy links, and downgrade; PostgreSQL migration and schema checks were also run in Compose.

`POST /links`, `GET /links`, and `DELETE /links/{short_code}` require a valid bearer token. Lists are scoped to the current user; deleting another user's link returns 404. Redirects remain public and are not rate limited. Deactivation continues to invalidate the Redis redirect cache.

Rate limiting uses an atomic Redis Lua fixed window, with no new rate-limit dependency. Redis stores counters: signup is limited to 5 requests/IP/minute, login to 10/IP/minute, and link creation to 20/user/minute. `SIGNUP_RATE_LIMIT`, `LOGIN_RATE_LIMIT`, `LINK_CREATE_RATE_LIMIT`, and `RATE_LIMIT_WINDOW_SECONDS` configure these values. Exceeded requests return 429 with `Retry-After`; Redis failures log a warning and fail open. Redirects are deliberately excluded.

M4 adds `JWT_SECRET`, `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES`, `SIGNUP_RATE_LIMIT`, `LOGIN_RATE_LIMIT`, `LINK_CREATE_RATE_LIMIT`, and `RATE_LIMIT_WINDOW_SECONDS` to `.env.example` and the app's Compose environment. Copy `.env.example` to `.env` if needed and replace the JWT placeholder with a random local secret before starting Compose. Never display or commit `.env`.

Tests added in `tests/test_auth.py`, `tests/test_rate_limit.py`, `tests/test_migrations.py`, and `tests/test_config.py`. Existing unauthenticated link API tests in `tests/test_links.py` now use test bearer credentials; its `/links` routing test now checks the authenticated list endpoint. The create and delete endpoint/cache invalidation tests in `tests/test_cache.py` now use an owner token. Redirect tests remain unauthenticated.

Run the M4 checks from `cmd`:

```cmd
cd /d "D:\mahesh official\project FFFF"
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
docker compose config --no-interpolate
docker compose up --build
```

For live checks, set a locally generated `JWT_SECRET` and `JWT_ALGORITHM=HS256` in ignored `.env`, then run:

```cmd
set API=http://127.0.0.1:8000
set EMAIL=m4-user@example.test
set PASSWORD=ReplaceThisWithALongLocalPassword
curl.exe -i -H "Content-Type: application/json" -d "{\"email\":\"%EMAIL%\",\"password\":\"%PASSWORD%\"}" %API%/auth/signup
curl.exe -i -H "Content-Type: application/json" -d "{\"email\":\"%EMAIL%\",\"password\":\"%PASSWORD%\"}" %API%/auth/login
```

Copy the `access_token` from the login response into `TOKEN`, and use the returned short code as `SHORT_CODE`:

```cmd
set TOKEN=PASTE_ACCESS_TOKEN_HERE
set SHORT_CODE=PASTE_SHORT_CODE_HERE
curl.exe -i -H "Authorization: Bearer %TOKEN%" -H "Content-Type: application/json" -d "{\"original_url\":\"https://example.com/m4-check\"}" %API%/links
curl.exe -i -H "Authorization: Bearer %TOKEN%" %API%/links
curl.exe -i %API%/%SHORT_CODE%
```

The redirect request intentionally has no token and should return 302. After the successful login above, send nine invalid-login requests (401), then another to hit the default login limit and see 429 with `Retry-After`:

```cmd
for /L %i in (1,1,9) do @curl.exe -sS -o NUL -w "%{http_code}\n" -H "Content-Type: application/json" -d "{\"email\":\"%EMAIL%\",\"password\":\"WrongPasswordForRateLimit\"}" %API%/auth/login
curl.exe -i -H "Content-Type: application/json" -d "{\"email\":\"%EMAIL%\",\"password\":\"WrongPasswordForRateLimit\"}" %API%/auth/login
curl.exe -i -X DELETE -H "Authorization: Bearer %TOKEN%" %API%/links/%SHORT_CODE%
docker compose exec redis redis-cli EXISTS "url_shortener:redirect:%SHORT_CODE%"
```

The owner delete returns 204 and the final Redis command should return 0. Stop containers with `docker compose down` (do not use `-v`).

## M5 — Nginx and replicas

Nginx is the only service published to the host. The app service exposes port 8000 only within Compose, so it can be scaled without host-port conflicts. Nginx passes Host, X-Real-IP, X-Forwarded-For, and X-Forwarded-Proto, and its access log includes the selected upstream address. It does not cache responses; public redirects keep their 302 status and Location header.

Nginx resolves the `app` service through Docker DNS at `127.0.0.11` with a five-second validity interval. Its variable-based `proxy_pass` causes it to resolve the service name dynamically, so scaling can take up to that interval to be reflected. This avoids manual Nginx reloads, at the cost of a short convergence delay.

The app trusts forwarded client IPs only when the TCP peer equals `TRUSTED_PROXY_IP=172.30.0.2`, the fixed Nginx address on the dedicated `172.30.0.0/24` proxy network. The app's dynamic addresses are constrained to `172.30.0.16/28`, outside the fixed Nginx address, so scaled app replicas cannot claim `.2`. Nginx overwrites (rather than appends to) the inbound X-Forwarded-For header with its observed remote address. Requests from any other peer ignore X-Forwarded-For. This uses the standard library and adds no dependency. Keep the proxy network and fixed addresses aligned if editing Compose; the subnet must not conflict with another Docker or host network.

On this Windows Docker Desktop host, localhost requests to the published port are NATed and Nginx sees the Docker gateway address (`172.30.0.16`), not `127.0.0.1`. Nginx cannot recover an address hidden by that NAT. The separate-client check below uses two app containers as distinct network clients; in deployment, ensure the network path to Nginx preserves the actual client source address or supplies it through a separately trusted upstream proxy.

Only the one-shot `migrate` service runs Alembic. Each app replica waits for that service to complete successfully and for PostgreSQL and Redis to be healthy, preventing concurrent migration attempts. The app container runs Uvicorn directly and keeps no replica-specific files or in-process request state; cache and rate-limit state remain in Redis, and persistent application data remains in PostgreSQL.

Create `.env` from the placeholder template if necessary, set a local database password and a locally generated JWT secret, and do not display or commit `.env`:

```cmd
cd /d "D:\mahesh official\project FFFF"
if not exist .env copy .env.example .env
notepad .env
```

Check Docker Desktop, validate the Compose file without interpolating local values, and start three replicas:

```cmd
docker version
docker compose version
docker info
docker compose config --no-interpolate
docker compose up --build --scale app=3
```

In another `cmd` window, send 30 requests through Nginx and inspect the Nginx access log. Each `upstream=` value identifies the app replica that handled that request; requests should appear across all three replica addresses:

```cmd
cd /d "D:\mahesh official\project FFFF"
for /L %i in (1,1,30) do @curl.exe -sS -o NUL -w "%{http_code}\n" http://127.0.0.1:8000/health
docker compose logs --since=2m nginx
```

The end-to-end auth check uses a unique email and a locally chosen password of at least 12 characters. Sign up and log in, then copy the returned token to `TOKEN`. Copy the create response's `short_code` to `SHORT_CODE`; the redirect request deliberately has no authorization header and should return 302 with a `Location` header:

```cmd
set API=http://127.0.0.1:8000
set EMAIL=m5-user@example.test
set PASSWORD=choose-a-local-password-of-12-chars
curl.exe -i -H "Content-Type: application/json" -d "{\"email\":\"%EMAIL%\",\"password\":\"%PASSWORD%\"}" %API%/auth/signup
curl.exe -i -H "Content-Type: application/json" -d "{\"email\":\"%EMAIL%\",\"password\":\"%PASSWORD%\"}" %API%/auth/login
set TOKEN=PASTE_ACCESS_TOKEN_HERE
curl.exe -i -H "Authorization: Bearer %TOKEN%" -H "Content-Type: application/json" -d "{\"original_url\":\"https://example.com/m5-check\"}" %API%/links
set SHORT_CODE=PASTE_SHORT_CODE_HERE
curl.exe -i %API%/%SHORT_CODE%
curl.exe -i -X DELETE -H "Authorization: Bearer %TOKEN%" %API%/links/%SHORT_CODE%
```

To confirm per-client rate-limit isolation in Compose, start with a fresh Redis rate-limit window and list the app container IDs. Send 11 invalid logins from one container (the last should be 429), then one from a different container (it should still be 401):

```cmd
docker ps --filter label=com.docker.compose.service=app --format "{{.Names}} {{.ID}}"
docker exec APP_CONTAINER_A python -c "import http.client,json; d=json.dumps({'email':'m5-probe@example.test','password':'Wrong-local-password'}); print([(lambda c:(c.request('POST','/auth/login',d,{'Content-Type':'application/json'}),c.getresponse().status)[1])(http.client.HTTPConnection('nginx',80)) for _ in range(11)])"
docker exec APP_CONTAINER_B python -c "import http.client,json; d=json.dumps({'email':'m5-probe@example.test','password':'Wrong-local-password'}); c=http.client.HTTPConnection('nginx',80); c.request('POST','/auth/login',d,{'Content-Type':'application/json'}); print(c.getresponse().status)"
```

To confirm the default per-IP login limit (10 requests per 60 seconds) and its `Retry-After` header, send ten invalid login attempts from the same client IP after the successful login above. The first nine should return 401; the tenth should return 429 with `Retry-After` because the successful login used one request from the window. Redis failures fail open with a warning; redirects are not rate limited.

```cmd
for /L %i in (1,1,9) do @curl.exe -sS -o NUL -w "%{http_code}\n" -H "Content-Type: application/json" -d "{\"email\":\"%EMAIL%\",\"password\":\"WrongPasswordForRateLimit\"}" %API%/auth/login
curl.exe -i -H "Content-Type: application/json" -d "{\"email\":\"%EMAIL%\",\"password\":\"WrongPasswordForRateLimit\"}" %API%/auth/login
```

Scaling changes may take up to five seconds to propagate through Nginx's Docker DNS cache. Scale down and back up with:

```cmd
docker compose up --scale app=1 -d
curl.exe -i http://127.0.0.1:8000/health
docker compose up --scale app=3 -d
curl.exe -i http://127.0.0.1:8000/health
```

When verification is complete, stop services without deleting the PostgreSQL named volume:

```cmd
docker compose down
```

Never use `docker compose down -v` or remove the volume as part of routine M5 verification.

## M6 — Analytics

Verification: 92 tests pass at 97% coverage, Ruff is clean, `alembic current` reports `003_clicks (head)`, and `alembic check` reports no new upgrade operations. A real PostgreSQL 16 Compose run built and started three healthy app replicas, Redis, Postgres, the one-shot migration service, and Nginx. The clicks table and `(link_id, clicked_at)` index were confirmed in PostgreSQL. Through Nginx, signup returned 201, login 200, link creation 201, and 20 public redirects returned 302; owner stats reported 20 clicks grouped as 10 each for `news.example` and `search.example`. The QR endpoint returned SVG, and the browser analytics page loaded Chart.js, the link list, chart, and QR. Nginx access logs showed requests served by all three replicas. A small local warm-cache timing sample measured 0.0082–0.0174 seconds before and 0.0054–0.0101 seconds after a 20-request burst; click logging was enabled for both samples, so this is a smoke comparison, not a pre-feature baseline or a claim about overhead.

The `003_clicks` Alembic migration adds `clicks` with `link_id` referencing `links.id` using `ON DELETE CASCADE`, UTC `clicked_at`, referrer capped at 2048 characters, and user-agent capped at 1024 characters. A composite `(link_id, clicked_at)` index supports both the link foreign-key lookup and the date-window statistics queries. PostgreSQL and SQLite are supported. Link deletion in the API still deactivates the link; its click history is retained. The FK cascades only if a link is physically deleted.

Redirects remain public 302 responses with no authentication change. After a successful redirect is sent, FastAPI runs click persistence as a background task using its own SQLAlchemy session. Logging failures emit a warning and cannot replace the redirect response. Unknown, inactive, or expired links do not enqueue click writes. The redirect cache key is versioned and positive cache values include `link_id`, so cache hits can log a click without a database read. Existing active-link TTL limits, short negative caching, and delete invalidation continue to apply.

`GET /links/{code}/stats` requires the owner token; another user's link or a legacy link without an owner returns 404. `total_clicks` is lifetime. `clicks_per_day` and `top_referrers` cover the selected UTC calendar-day window: 30 days by default, configurable from 1 through 365 with `?days=`, with missing daily buckets returned as zero. Referrers are grouped by host and an empty referrer is `direct`; top results are limited to 10.

`GET /links/{code}/qr` has the same owner-only 404 behavior and generates SVG on demand with Segno; the app writes no QR files. The encoded short URL uses required `BASE_URL`, not a hardcoded host. Chart.js 4.4.9 is loaded from jsDelivr with Subresource Integrity; the analytics page is served at `/analytics` without a build step. The page supports login or pasting a token. The JWT exists only in JavaScript memory and is not placed in a URL, local storage, or a cookie; reloading the page requires signing in or pasting it again.

Install, test, lint, and migrate locally from `cmd`:

```cmd
cd /d "D:\mahesh official\project FFFF"
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
```

For Compose verification, set `BASE_URL=http://127.0.0.1:8000` in the local ignored `.env` for this host-only test (use the actual externally reachable URL when sharing/scanning QR codes). Ensure the existing PostgreSQL and JWT values are set locally; never commit `.env`. Build three replicas and access the app only through Nginx:

```cmd
cd /d "D:\mahesh official\project FFFF"
docker compose config --no-interpolate
docker compose up --build --scale app=3
```

In another `cmd` window, sign up and log in using a unique email and a password of at least 12 characters. Copy the access token to `TOKEN`, and use the returned link code as `SHORT_CODE`:

```cmd
set API=http://127.0.0.1:8000
set EMAIL=m6-user@example.test
set PASSWORD=choose-a-local-password-of-12-chars
curl.exe -i -H "Content-Type: application/json" -d "{\"email\":\"%EMAIL%\",\"password\":\"%PASSWORD%\"}" %API%/auth/signup
curl.exe -i -H "Content-Type: application/json" -d "{\"email\":\"%EMAIL%\",\"password\":\"%PASSWORD%\"}" %API%/auth/login
set TOKEN=PASTE_ACCESS_TOKEN_HERE
curl.exe -i -H "Authorization: Bearer %TOKEN%" -H "Content-Type: application/json" -d "{\"original_url\":\"https://example.com/m6-check\"}" %API%/links
set SHORT_CODE=PASTE_SHORT_CODE_HERE
```

Send 20 redirects with two different referrer hosts, then retrieve the owner-only stats and QR responses. Curl does not follow redirects unless `-L` is supplied:

```cmd
for /L %i in (1,1,10) do @curl.exe -sS -o NUL -w "%{http_code}\n" -H "Referer: https://news.example/story-%i" %API%/%SHORT_CODE%
for /L %i in (1,1,10) do @curl.exe -sS -o NUL -w "%{http_code}\n" -H "Referer: https://search.example/result-%i" %API%/%SHORT_CODE%
curl.exe -i -H "Authorization: Bearer %TOKEN%" "%API%/links/%SHORT_CODE%/stats"
curl.exe -i -H "Authorization: Bearer %TOKEN%" "%API%/links/%SHORT_CODE%/stats?days=7"
curl.exe -i -H "Authorization: Bearer %TOKEN%" "%API%/links/%SHORT_CODE%/qr"
```

Open `http://127.0.0.1:8000/analytics` in a browser to log in/paste the token, select a link, and view the chart, referrers, and authenticated QR image. The page needs browser internet access for the integrity-pinned Chart.js CDN.

For a quick warm-cache response-time comparison, collect a small baseline before the 20-request burst, then collect another sample after it. `time_starttransfer` is the response-start time and `time_total` is client-observed duration; the background write is scheduled after the response:

```cmd
for /L %i in (1,1,5) do @curl.exe -sS -o NUL -w "%{time_starttransfer} %{time_total}\n" %API%/%SHORT_CODE%
for /L %i in (1,1,20) do @curl.exe -sS -o NUL -w "%{time_starttransfer} %{time_total}\n" %API%/%SHORT_CODE%
```

Inspect traffic distribution and the migrated index if needed:

```cmd
docker compose logs --since=2m nginx
docker compose exec db psql -U url_shortener -d url_shortener -c "SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'clicks';"
```

Always stop the stack without deleting the database volume:

```cmd
docker compose down
```

## M7 — Observability

Verification: 98 tests pass at 97% coverage, Ruff is clean, Compose configuration and dashboard JSON validate, and `docker compose up --build --scale app=3` started three healthy app replicas with Prometheus and Grafana. Prometheus reported all three app targets UP with distinct IP:port `instance` labels. A live signup/login/link-creation flow succeeded; 200 redirects returned 302 and five unknown-code requests returned 404. The Prometheus expressions returned live values (example snapshot: 3.92 RPS, p95 9.8 ms, 100% cache hits, and 0% 5xx); Grafana loaded the provisioned dashboard with exactly four panels and per-replica RPS series. Scaling to one replica yielded one UP target; scaling back to three yielded three UP targets. Nginx returned 404 for public `/metrics`. Grafana emitted an image plugin `xychart` duplicate-registration error and routine migration warnings, but provisioning, datasource queries, and all dashboard panels worked.

The app exports `http_requests_total` and `http_request_duration_seconds` with bounded `method`, `status_class`, and route-template labels. The latency histogram measures through the final response-body event. Unmatched paths use the fixed `unmatched` label and nonstandard methods use `OTHER`; redirect codes share the `/{short_code}` template. Histogram buckets are 2, 5, 10, 25, 50, 100, 250, and 500 ms, then 1 and 2.5 seconds. `redirect_cache_requests_total` has a `result` label of `hit` or `miss` and includes Redis read failures as misses. `/metrics` is omitted from its own HTTP instrumentation and Nginx returns 404 for that path; Prometheus reaches it directly over the internal Compose network.

Each app container runs one Uvicorn process, so Prometheus multiprocess mode is not needed. Counters are local to each replica and reset when that replica restarts; Prometheus `rate()` queries handle counter resets. Prometheus DNS A-record discovery queries the Docker `app` service every five seconds. Each resolved replica IP and port becomes a separate target and `instance` label, allowing each container to be scraped directly and scale changes to be discovered on the next refresh.

Prometheus and Grafana use pinned images (`prom/prometheus:v2.55.1` and `grafana/grafana:11.4.0`). Prometheus keeps up to 24 hours/256 MB of local time series in the named `prometheus_data` volume. Grafana provisions its Prometheus datasource and dashboard from files; no dashboard setup clicks or persisted Grafana volume are required. The dashboard refreshes every five seconds with a 15-minute default range and has exactly four panels: total and per-replica RPS, p95 latency, cache hit rate, and 5xx share. Cache and error ratios return zero rather than NaN when there is no traffic. Grafana credentials come from `GRAFANA_ADMIN_USER` and `GRAFANA_ADMIN_PASSWORD` in the ignored local `.env`; `.env.example` contains placeholders only.

The Python dependency is pinned as `prometheus-client==0.21.1`. Run unit tests and lint:

```cmd
cd /d "D:\mahesh official\project FFFF"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

For live verification, set local Grafana credentials in `.env` and use the same local Postgres, JWT, and `BASE_URL` configuration as M6. Build and start three replicas:

```cmd
cd /d "D:\mahesh official\project FFFF"
docker compose config --no-interpolate
docker compose up --build --scale app=3
```

Open `http://127.0.0.1:9090/targets` and confirm all three `url-shortener` app targets are UP. Grafana is at `http://127.0.0.1:3000`; sign in with the local credentials and open the provisioned URL Shortener dashboard. Create a link through `/docs`, send about 200 redirects and several requests for a valid-looking unknown seven-character code through Nginx at port 8000, then confirm the four panels show traffic. The per-replica RPS series should identify each instance. `GET http://127.0.0.1:8000/metrics` must return 404; the metrics endpoint is for internal scraping only.

In another `cmd` window, scale down and back up and watch the Prometheus targets page for discovery updates (allow at least one five-second DNS refresh interval):

```cmd
cd /d "D:\mahesh official\project FFFF"
docker compose up --scale app=1 -d
docker compose up --scale app=3 -d
```

When verification is complete, stop Compose without deleting either named volume:

```cmd
docker compose down
```

## M8 — Load testing

Verification: 103 tests pass at 97% coverage, Ruff is clean, the load-test Compose override validates, and both k6 summary exports, the comparison PNG, and the Markdown table were generated. Each run used three app replicas, a 30-second warm-up at 2 requests/second, then 2 minutes at 10 requests/second with the same profile: 95% valid short codes and 5% unknown codes. Redirects were not followed. Each retained k6 run created one unique user and 100 links through Nginx during setup, then reused its token and codes for warm-up and measured requests; signup, login, and link creation were not in the hot loop. Both runs passed all status checks, had zero dropped iterations, and reported a 0% unexpected-response rate. The setup-created users, links, and click rows remain in the preserved PostgreSQL volume for inspection.

The measured comparison was:

| Metric | With Redis | Without Redis |
| --- | ---: | ---: |
| RPS | 10.01 | 10.01 |
| p50 latency | 9.16 ms | 8.92 ms |
| p95 latency | 12.16 ms | 13.09 ms |
| p99 latency | 15.06 ms | 19.35 ms |
| Unexpected response rate | 0.000% | 0.000% |

These are single-laptop results, not a production capacity claim. The Windows host has an Intel Core 5 120U CPU, 12 logical processors, and 15.7 GiB RAM. Docker Desktop's Linux engine, k6, Nginx, all three app replicas, PostgreSQL, Redis, Prometheus, and Grafana share the same machine and compete for CPU and other resources. The k6 container connects to `http://nginx:80` on the Compose `app_proxy` network, so it measures the Nginx route rather than calling replicas directly; same-host traffic avoids host-port/NAT traversal but does not model a remote client.

`docker-compose.loadtest.yml` adds a profile-scoped `grafana/k6:0.54.0` service and raises only the test setup limits (signup 20/minute, login 20/minute, link creation 200/minute). Normal Compose configuration and its default rate limits are unchanged. Redirects are not rate limited, and Redis remains online in both modes for rate limiting. `REDIRECT_CACHE_ENABLED` defaults to `true`; setting it to `false` bypasses Redis cache reads and writes without attempting a Redis connection, avoiding M3 fail-open timeout latency. Bypassed lookups are recorded as cache misses. Grafana showed the cache hit rate rise during the Redis run and fall to 0% during the uncached run. k6's built-in `http_req_failed` also counts the intentional 404 responses; use the script's status checks and `measured_redirect_error_rate` for the unexpected-response rate.

The only result files retained are `loadtest/results/with-redis.json`, `loadtest/results/without-redis.json`, `loadtest/results/comparison.png`, and `loadtest/results/comparison.md`. Matplotlib is pinned as a development-only dependency for PNG creation.

To reproduce from `cmd`, ensure local `.env` contains the existing database/JWT settings and local Grafana credentials; no secret values belong in this file or in Git. For this host, set `BASE_URL=http://127.0.0.1:8000` and provide `GRAFANA_ADMIN_USER` and `GRAFANA_ADMIN_PASSWORD` in the current terminal environment. The password used for the live run was temporary and was not recorded. Validate and start three replicas:

```cmd
cd /d "D:\mahesh official\project FFFF"
set BASE_URL=http://127.0.0.1:8000
set GRAFANA_ADMIN_USER=YOUR_LOCAL_GRAFANA_USER
set GRAFANA_ADMIN_PASSWORD=YOUR_PRIVATE_LOCAL_PASSWORD
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
docker compose -f docker-compose.yml -f docker-compose.loadtest.yml config --quiet
docker compose -f docker-compose.yml -f docker-compose.loadtest.yml up --build --scale app=3 -d
```

In the same terminal, run the cached case, switch only the app environment, allow Nginx's DNS refresh interval to pass, and run the uncached case:

```cmd
set REDIRECT_CACHE_ENABLED=true
docker compose -f docker-compose.yml -f docker-compose.loadtest.yml run --rm k6 run --summary-export=/results/with-redis.json /scripts/redirects.js
set REDIRECT_CACHE_ENABLED=false
docker compose -f docker-compose.yml -f docker-compose.loadtest.yml up -d --no-deps --force-recreate --scale app=3 app
timeout /t 6 /nobreak
docker compose -f docker-compose.yml -f docker-compose.loadtest.yml run --rm k6 run --summary-export=/results/without-redis.json /scripts/redirects.js
.\.venv\Scripts\python.exe loadtest\compare_results.py --with-redis loadtest\results\with-redis.json --without-redis loadtest\results\without-redis.json --output-dir loadtest\results
```

The k6 container resolves `nginx` on the shared Compose network and sends requests to its internal port 80. During each run, open the Grafana dashboard at `http://127.0.0.1:3000/d/url-shortener-overview/url-shortener-observability` to view RPS, p95 latency, and cache hit rate. Restore the ordinary Compose configuration (cache defaults on and test-only rate overrides are absent), then stop the stack without deleting the PostgreSQL volume:

```cmd
set REDIRECT_CACHE_ENABLED=true
docker compose -f docker-compose.yml up -d --scale app=3
docker compose down
```

The live run used the same `docker compose down` cleanup and preserved the PostgreSQL named volume.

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

## M9 — CI/CD

`.github/workflows/ci.yml` runs for pushes to `master`, pushes of tags matching `m*-complete` or `v*`, and pull requests targeting `master`. Concurrency is grouped by workflow and ref, with stale runs cancelled. The checks job uses Python 3.12 with pip caching, installs `requirements-dev.txt`, runs Ruff and pytest with coverage, runs `pip-audit` against `requirements.txt`, and validates Compose using dummy environment values. Tests use SQLite and fake Redis/cache/rate-limit implementations, so no service containers are needed.

The workflow builds the Dockerfile on every push and pull request. The no-push build job has `contents: read`; a separate push-only job runs after checks and the build, authenticates to GHCR with the built-in `GITHUB_TOKEN`, and alone has `packages: write`. The publish job rebuilds the image to push it, keeping package-write permissions out of the general build and PR jobs. The lowercase image name is `ghcr.io/mahi59185/url-shortener`. Tags are `sha-<short>` for every publish, `latest` on `master`, and the matching Git tag. `docker/metadata-action` supplies `org.opencontainers.image.source=https://github.com/mahi59185/url-shortener`. The workflow uses GitHub/Docker-owned actions: `actions/checkout@v4`, `actions/setup-python@v5`, `docker/setup-buildx-action@v3`, `docker/login-action@v3`, `docker/metadata-action@v5`, and `docker/build-push-action@v6`.

The M9 dependency audit initially found 38 rows (25 distinct advisory IDs) in PyJWT, python-dotenv, and Starlette. By approval, `requirements.txt` was updated to PyJWT 2.15.1, python-dotenv 1.2.4, FastAPI 0.168.0, and Starlette 1.10.0. The final `pip-audit` run found no known vulnerabilities. `pip-audit==2.10.1` is installed as a CI tool, not added to the application or development requirements. The dependency upgrade changes no application code; all 103 tests pass. Coverage displays as 97% (96.63% exact). Test output includes warnings about Starlette's TestClient integration, the short test-only JWT key, and Alembic's `path_separator` setting.

`README.md` contains a CI status badge and brief local-run instructions. GHCR packages are private by default; after the first publish, make the package public in the GitHub profile's **Packages → url-shortener → Package settings → Change visibility → Public**, then confirm the package name. This makes the image publicly accessible.

Local M9 verification commands from PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt
docker build -t url-shortener:m9-ci .
```

Validate Compose without using local `.env` values by setting dummy values first:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://ci:ci@db:5432/ci"
$env:POSTGRES_DB = "ci"
$env:POSTGRES_USER = "ci"
$env:POSTGRES_PASSWORD = "ci-only-dummy-password"
$env:JWT_SECRET = "ci-only-jwt-secret-not-for-production"
$env:JWT_ALGORITHM = "HS256"
$env:BASE_URL = "http://127.0.0.1:8000"
$env:GRAFANA_ADMIN_USER = "ci"
$env:GRAFANA_ADMIN_PASSWORD = "ci-only-dummy-password"
docker compose config
```

Workflow syntax was validated with the checksum-verified official `actionlint` v1.7.12 release:

```powershell
actionlint .github\workflows\ci.yml
```

Current project state: M9 is complete; the GitHub Actions run is green, the commit is pushed to `origin/master`, and the `m9-complete` tag exists.

## M11 — Polish

Status: documentation and screenshots complete. M10 remains skipped.

`README.md` documents the architecture, API, design and security decisions, local Compose run steps, limitations, CI/GHCR pipeline, actual M8 results, and Shortify's page routes and behaviors. It retains the existing CI badge. The comparison chart is linked from `loadtest/results/comparison.png`; the table records the measured values and notes the 10 requests/second load and single-laptop caveat. The README links the dashboard, History, Statistics, Prometheus targets, and Grafana screenshots with captions.

`docs/screenshots/` contains `dashboard.png`, `histroy.png`, `statatics.png`, `prometheus-targets.png`, and `grafana.png`; the README links each using its current filename. `DEMO_SCRIPT.md` provides a timed live walkthrough using the existing app and comparison chart.

Validation:

- `.\.venv\Scripts\python.exe -m pytest -q`: 103 passed; 97% coverage.
- `docker compose config --no-interpolate`: passed.
- Links, image paths, API routes, and documented Compose commands were checked against the repository.

Suggested commit: `M11: Polish project documentation`. Create the `m11-complete` tag only after you confirm.

## Shortify UI (branch `ui-pages`)

FastAPI serves the Shortify landing page at `/`, plus `/login`, `/signup`, `/logout`, `/dashboard`, `/dashboard/links`, `/dashboard/links/{short_code}`, and `/dashboard/analytics`. The legacy `/analytics` route now returns a 302 to `/dashboard/analytics`. UI routes are registered before the one-segment `/{short_code}` redirect route; fixed page paths cannot match a valid seven-character base62 code. Redirect logic and existing API response shapes remain unchanged.

The UI reuses the authenticated `/links`, per-link `/links/{short_code}/stats`, and `/links/{short_code}/qr` endpoints; no summary endpoint or dependency was added. Dashboard analytics aggregate the existing per-link stats with at most four concurrent requests, so request count grows with the user's number of links. The API returns at most ten referrers per link, so aggregate referrers are based on those per-link top-ten lists. Deleting a link deactivates it; history retains it with an Inactive status.

The bearer JWT stays in `sessionStorage`, survives same-tab navigation and refresh, and is never placed in a URL. Because JavaScript can read it, XSS remains a token-exposure risk; user values are inserted as text, destination links are limited to HTTP(S), and the UI pages use a restrictive CSP. Chart.js 4.4.9 is loaded with SRI. Theme preference is remembered in `localStorage`, with `prefers-color-scheme` used initially; clipboard reading is opt-in and off by default. Existing JWT expiry remains 30 minutes, and an API 401 clears the session and returns to login with a session-expired notice.

UI metrics use fixed route templates rather than user-specific path labels. Static `/assets/` requests are excluded from HTTP request metrics. The UI remains stateless for three app replicas behind Nginx.

The latest UI polish centers content in a max-width container and aligns it with the header. `/dashboard/links` reuses the dashboard's shortener flow and provides local filtering by short code or original URL; search does not issue network requests.

Verification:

- `.\.venv\Scripts\python.exe -m pytest -q`: 118 passed; 97% coverage.
- `.\.venv\Scripts\python.exe -m ruff check .`: clean.
- `docker compose config --no-interpolate`: valid.
- `git diff --check`: clean.
- Live browser checks on three app replicas covered account flow, creating and redirecting links, real history/statistics, detail chart/referrers/QR, copy, responsive expandable history, delete confirmation/deactivation, refresh, and Back/Forward. The legacy `/analytics` route redirects to the new statistics page.
- Live demo stack command: `docker compose up --build -d --scale app=3`. It remains running; stop it with `docker compose down` (do not use `-v`).

Suggested commit: `Add Shortify multi-page web UI`.
