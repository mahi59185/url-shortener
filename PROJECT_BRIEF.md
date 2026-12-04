# URL Shortener Platform (Zero-Cost Edition)

## Summary

A URL shortener where users sign up, turn long URLs into short links, and see click analytics. It runs entirely on free tools: Docker, PostgreSQL, Redis, Nginx, Prometheus, Grafana, GitHub Actions, and FastAPI-based Python. The project demonstrates caching, load balancing, observability, load testing, CI/CD, Kubernetes, and security.

## Problems this solves

### User problems

- Long URLs are ugly, difficult to share, and may break in messages.
- Link owners cannot see whether anyone clicked.
- Offline sharing needs a QR code.

### Engineering problems

- Redirects are read-heavy, so the database must not be hit on every request.
- One server is a single point of failure and bottleneck.
- Working code is not proof of production readiness.
- Shorteners face abuse.
- Code must build, test, and ship automatically.

## Recruiter evidence

- Live demo or video: paste a URL, receive a short link, click it, and view analytics.
- Clean UI with QR code and click analytics.
- README with screenshots and architecture explanations.
- REST API design with validation and correct status codes.
- PostgreSQL schema, migrations, and an indexed unique short code.
- Redis cache-aside behavior, TTL, invalidation, and hit-rate metrics.
- Three app replicas behind Nginx.
- Grafana panels for RPS, p95 latency, cache hit rate, and errors.
- k6 comparison of Redis and non-Redis behavior.
- Password hashing, JWT expiry, rate limiting, URL allowlisting, and security scanning.
- CI badges, GHCR images, Docker Compose, and Kubernetes manifests.
- Unit and integration tests with coverage.
- Architecture diagram and design decisions.

## Scope

MVP must include signup/login, short-link creation, redirects, click counting, Redis caching, Nginx with three replicas, and Docker Compose.

Showcase features include analytics, QR codes, Prometheus/Grafana, k6 load tests, GitHub Actions CI, and Kubernetes on kind.

Non-goals include custom domains, paid hosting, team accounts, billing, advanced link editing, and a mobile app.

## Tech stack

Python 3.12, FastAPI, PostgreSQL, Redis, Nginx, SQLAlchemy, Alembic, pytest, Prometheus client, Grafana, k6, Chart.js, Docker and Compose, GitHub Actions, GHCR, and kind. Do not add paid services or new tools without approval.

## Core design decisions

- Short code: random base62, seven characters, with collision checking and retry.
- Redirect: HTTP 302, not 301.
- Redirect flow: Redis lookup, PostgreSQL lookup on a miss, cache with a TTL, then redirect.
- Click logging: asynchronous in a background task.
- The app is stateless and replicas are interchangeable.
- Secrets use environment variables only; retain a committed `.env.example`.
- Allowed URLs use only HTTP and HTTPS, have a maximum length of 2048 characters, and reject malformed input.

## Data model

- `users`: id, email, password_hash, created_at
- `links`: id, user_id, short_code, original_url, created_at, expires_at, is_active
- `clicks`: id, link_id, clicked_at, referrer, user_agent

The M1 `links.user_id` column is nullable. It becomes required in M4.

## Main endpoints

- `POST /auth/signup`
- `POST /auth/login`
- `POST /links`
- `GET /links`
- `DELETE /links/{code}`
- `GET /{short_code}`
- `GET /links/{code}/stats`
- `GET /links/{code}/qr`
- `GET /health`
- `GET /metrics`

## Milestones

M0 Setup: repository, Git, `.gitignore`, `.env.example`, brief and rules files.

M1 Core API: create links and redirects work; validation and basic tests pass.

M2 Dockerize: Docker Compose starts the app and PostgreSQL.

M3 Redis cache: cache hit/miss tests and delete invalidation.

M4 Auth and security: signup/login, hashed passwords, JWT expiry, rate limiting, and per-user links.

M5 Nginx and replicas: scaling to three app replicas works.

M6 Analytics: asynchronous click logging, stats endpoint, Chart.js page, and QR codes.

M7 Observability: Prometheus and Grafana panels.

M8 Load testing: k6 comparison with and without Redis.

M9 CI/CD: tests, lint, pip-audit, image build, and GHCR push.

M10 Kubernetes: Deployment, Service, ConfigMap, and Secret on kind.

M11 Polish: README, architecture diagram, screenshots, and demo video.
