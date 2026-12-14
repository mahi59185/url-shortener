# URL Shortener

A Docker Compose URL shortener with authenticated link management, fast redirects, click analytics, and monitoring.

[![CI](https://github.com/mahi59185/url-shortener/actions/workflows/ci.yml/badge.svg)](https://github.com/mahi59185/url-shortener/actions/workflows/ci.yml)

## What it does

Users can sign up, create short links, and review click activity in the Shortify web UI. Redirects go through Nginx to three FastAPI replicas; Redis caches redirect lookups, and PostgreSQL stores users, links, and click events. Link details and statistics include clicks-per-day charts, referrers, and QR codes.

The project also includes Prometheus/Grafana monitoring, k6 load-test results, and a GitHub Actions pipeline that tests and audits the project and builds its Docker image.

## Shortify UI

The FastAPI-served UI has separate pages for its main flows:

| Route | Page |
| --- | --- |
| `/` | Public landing page with sign-in and registration links. |
| `/login` | Sign in. |
| `/signup` | Create an account. |
| `/logout` | Clear the browser session and return to sign-in. |
| `/dashboard` | Create links and view the newest links. |
| `/dashboard/links` | Link history with click totals, status, QR codes, deletion, and client-side search. |
| `/dashboard/links/{short_code}` | A link's daily clicks, referrers, QR code, copy action, and delete action. |
| `/dashboard/analytics` | Aggregate clicks-per-day chart and referrers. |

Unauthenticated visitors to dashboard pages are sent to sign-in and returned to their requested page after authentication. The legacy `/analytics` URL redirects to `/dashboard/analytics`.

## Architecture

```mermaid
flowchart LR
    client[Client / browser] -->|HTTP| nginx[Nginx]
    k6[k6 load generator] -->|load through Compose network| nginx

    subgraph backend[Compose backend network]
        app1[FastAPI replica 1]
        app2[FastAPI replica 2]
        app3[FastAPI replica 3]
        app1 --> postgres[(PostgreSQL)]
        app2 --> postgres
        app3 --> postgres
        app1 <--> redis[(Redis)]
        app2 <--> redis
        app3 <--> redis
        prometheus[Prometheus] -.->|internal scrape: /metrics| app1
        prometheus -.->|internal scrape: /metrics| app2
        prometheus -.->|internal scrape: /metrics| app3
        grafana[Grafana] --> prometheus
    end

    nginx --> app1
    nginx --> app2
    nginx --> app3
    nginx -.->|public /metrics denied| metrics_note["Public /metrics requests return 404"]
```

Prometheus scrapes `/metrics` on the internal backend network. Nginx rejects public `/metrics` requests.

## Screenshots

![Create-a-link screen](docs/screenshots/dashboard.png)

*Create-a-link screen.*

![Link history table](docs/screenshots/histroy.png)

*Link history table.*

![Analytics page](docs/screenshots/statatics.png)

*Analytics page.*

![Prometheus scrape targets](docs/screenshots/prometheus-targets.png)

*Prometheus scrape targets.*

![Observability dashboard](docs/screenshots/grafana.png)

*Observability dashboard.*

## Key design decisions

- **302 redirects, not 301:** redirects remain temporary instead of asking clients to retain a permanent mapping when a destination may later change.
- **Redis cache-aside:** redirect lookups check Redis before PostgreSQL. Positive and negative results use TTLs; link creation/deactivation invalidates the corresponding cached entry.
- **Asynchronous click logging:** click events are recorded as a FastAPI background task after the redirect response is sent.
- **Stateless replicas:** app replicas share PostgreSQL and Redis rather than relying on per-process link state.
- **Redis-backed rate limiting, fail-open:** signup, login, and link creation limits use Redis. If Redis is unavailable, requests are allowed rather than blocking the application.
- **Argon2id and expiring JWTs:** passwords are stored as Argon2id hashes, and access tokens carry an expiration (30 minutes by default).
- **Trusted-proxy client IP:** forwarded client IP data is accepted only when the immediate peer is the configured Nginx proxy.

## Load-test results

The two M8 runs used the same light profile: 10 requests/second through Nginx with three app replicas, using 95% valid codes and 5% unknown codes. The measured difference is modest; p50 was slightly lower without the redirect cache, while p95 and p99 were higher. These single-laptop results are skewed because k6, Nginx, the app replicas, PostgreSQL, Redis, Prometheus, and Grafana share the same machine. They do not establish a general performance advantage.

| Metric | With Redis | Without Redis |
| --- | ---: | ---: |
| RPS | 10.01 | 10.01 |
| p50 latency | 9.16 ms | 8.92 ms |
| p95 latency | 12.16 ms | 13.09 ms |
| p99 latency | 15.06 ms | 19.35 ms |
| Unexpected-response/error rate | 0.000% | 0.000% |

![M8 comparison: latency by percentile, throughput, and error rate](docs/screenshots/k6-comparison.png)

*With Redis vs without Redis.*

The error rate is the scenario's unexpected-response rate; the intentionally requested `404` responses for unknown codes were expected.

![M8 load-test comparison chart](loadtest/results/comparison.png)

## Security and testing

- Passwords use Argon2id hashing; JWT access tokens expire.
- Link creation validates HTTP/HTTPS URLs, and link management and analytics require authentication and ownership.
- Signup, login, and link creation use Redis-backed rate limits; these fail open if Redis is unavailable.
- Forwarded client IPs are trusted only from the configured proxy. `/metrics` is internal to the Compose backend network.
- The latest local test run passed **118 tests** with **97% coverage**.

## CI/CD

The CI status badge above links to the repository's `ci.yml` workflow. GitHub Actions runs Ruff, pytest with coverage, `pip-audit`, Compose validation, and a Docker build. Eligible pushes publish the image to **`ghcr.io/mahi59185/url-shortener`**.

## Run locally

In PowerShell, create a local environment file from the placeholder template if one does not already exist. Set `BASE_URL` in `.env` to `http://127.0.0.1:8000` for local short links, then start the stack:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up --build --scale app=3 -d
docker compose ps
```

Use the placeholders in `.env.example` for a local demo only. Open [Shortify](http://127.0.0.1:8000/) to register or sign in, or use [the API docs](http://127.0.0.1:8000/docs). The analytics page is at [http://127.0.0.1:8000/dashboard/analytics](http://127.0.0.1:8000/dashboard/analytics); the legacy `/analytics` URL redirects there. Grafana is at [http://127.0.0.1:3000](http://127.0.0.1:3000).

Stop the containers with `docker compose down`. This does not remove the named data volumes.

## API endpoints

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| `POST` | `/auth/signup` | Public | Create an account (`201`). |
| `POST` | `/auth/login` | Public | Authenticate and receive an expiring access token. |
| `POST` | `/links` | Bearer token | Create a short link (`201`). |
| `GET` | `/links` | Bearer token | List the signed-in user's links. |
| `DELETE` | `/links/{short_code}` | Link owner | Deactivate a link (`204`). |
| `GET` | `/{short_code}` | Public | Redirect (`302`) or return `404` for an unavailable code. |
| `GET` | `/links/{short_code}/stats` | Link owner | Read click totals, daily counts, and referrers. |
| `GET` | `/links/{short_code}/qr` | Link owner | Return an SVG QR code. |
| `GET` | `/analytics` | Public page | Redirect (`302`) to `/dashboard/analytics`. |
| `GET` | `/health` | Public | Return application health. |
| `GET` | `/metrics` | Internal only | Prometheus scrape endpoint; Nginx returns `404` for public requests. |

## Known limitations

- Legacy links without an owner can remain from the earlier schema and are not associated with a user's account.
- Rate limiting fails open when Redis is unavailable.
- On Windows, Docker Desktop localhost NAT can cause Nginx to see a Docker gateway address instead of the original localhost client IP.
- Kubernetes (M10) is not implemented.
