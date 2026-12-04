import logging

from fastapi import FastAPI

from app.api.analytics import router as analytics_router
from app.api.auth import router as auth_router
from app.api.links import router as links_router
from app.api.redirects import router as redirects_router
from app.config import get_database_url
from app.observability import HttpMetricsMiddleware, metrics_response

logging.basicConfig(level=logging.INFO)

app = FastAPI(title="URL Shortener")
app.state.database_url = get_database_url()
app.add_middleware(HttpMetricsMiddleware)
app.add_api_route("/health", lambda: {"status": "ok"}, methods=["GET"])
app.add_api_route(
    "/metrics",
    metrics_response,
    methods=["GET"],
    include_in_schema=False,
)
app.include_router(auth_router)
app.include_router(analytics_router)
app.include_router(links_router)
app.include_router(redirects_router)
