# 2-3 Minute Demo Script

**Target length:** about 2 minutes 50 seconds. Start with a local Compose stack and a browser ready. Use a demo account created for the recording; do not show account credentials.

| Time | Show and do | Say |
| --- | --- | --- |
| 0:00-0:20 | In PowerShell, run the setup commands below and show the three app replicas in `docker compose ps`. | "This is a Docker Compose URL shortener with three FastAPI replicas behind Nginx." |
| 0:20-0:55 | Open `http://127.0.0.1:8000/docs`. Use `POST /auth/signup`, then `POST /auth/login`; authorize with the returned bearer token. Use `POST /links` with an original URL and copy the returned short URL. | "The API creates an account-owned short link and returns its shareable URL." |
| 0:55-1:15 | Paste the short URL into a new browser tab and click it. Optionally show the redirect request in the browser's Network panel to point out the `302` response. | "The short URL redirects through Nginx. Redirects use `302`, so clients are not told to cache a permanent destination." |
| 1:15-1:45 | Open `http://127.0.0.1:8000/analytics`, sign in, select the link, and reload the link list if needed to show the click chart, referrers, and QR code. | "Click logging runs after the redirect response; the owner can inspect daily clicks and referrers here." |
| 1:45-2:10 | Open the Grafana dashboard URL below. Show RPS, p95 latency, and cache hit rate; make a few short-link requests if the panels need activity. | "Prometheus scrapes the app internally, and Grafana shows request and cache behavior. The public Nginx route blocks `/metrics`." |
| 2:10-2:35 | Open `loadtest/results/comparison.png` in the repository or show the embedded chart in the README. | "The M8 run was only 10 requests per second. Throughput was effectively the same; the modest latency differences are single-laptop measurements, not a general speed claim." |
| 2:35-2:50 | Show the CI badge in the README, then the matching workflow page if time allows. | "GitHub Actions runs tests, lint, dependency auditing, Compose validation, and the Docker build; eligible pushes publish to GHCR." |

## Commands

Run these from the repository root in PowerShell. If `.env` does not exist, copy the placeholder template and set `BASE_URL` to `http://127.0.0.1:8000` in that file before starting the stack.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up --build --scale app=3 -d
docker compose ps
```

The Grafana dashboard is at:

`http://127.0.0.1:3000/d/url-shortener-overview/url-shortener-observability`

After recording, stop the stack with `docker compose down` (without `-v` to retain the named data volumes).
