# URL Shortener

A FastAPI URL shortener with PostgreSQL, Redis caching, and link analytics.

[![CI](https://github.com/mahi59185/url-shortener/actions/workflows/ci.yml/badge.svg)](https://github.com/mahi59185/url-shortener/actions/workflows/ci.yml)

## Run locally

Copy `.env.example` to `.env`, replace its placeholder values with local settings, then run:

```cmd
docker compose up --build
```

Open `http://127.0.0.1:8000/docs` to explore the API.
