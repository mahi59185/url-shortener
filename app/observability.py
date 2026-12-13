from time import perf_counter

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REGISTRY = CollectorRegistry()

HTTP_REQUESTS = Counter(
    "http_requests",
    "HTTP requests served by the application.",
    ("method", "status_class", "route"),
    registry=REGISTRY,
)
HTTP_REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds.",
    ("method", "status_class", "route"),
    buckets=(0.002, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5),
    registry=REGISTRY,
)
REDIRECT_CACHE_REQUESTS = Counter(
    "redirect_cache_requests",
    "Redirect cache lookups by result.",
    ("result",),
    registry=REGISTRY,
)

_HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}


class HttpMetricsMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["path"] == "/metrics"
            or scope["path"] == "/assets"
            or scope["path"].startswith("/assets/")
        ):
            await self.app(scope, receive, send)
            return

        started_at = perf_counter()
        status_code = 500
        recorded = False

        async def send_with_metrics(message: Message) -> None:
            nonlocal status_code, recorded
            if message["type"] == "http.response.start":
                status_code = message["status"]

            await send(message)

            if (
                message["type"] == "http.response.body"
                and not message.get("more_body", False)
                and not recorded
            ):
                self._record(scope, status_code, started_at)
                recorded = True

        try:
            await self.app(scope, receive, send_with_metrics)
        except Exception:
            if not recorded:
                self._record(scope, status_code, started_at)
            raise

    @staticmethod
    def _record(scope: Scope, status_code: int, started_at: float) -> None:
        route = scope.get("route")
        route_template = getattr(route, "path", "unmatched")
        method = scope.get("method", "")
        if method not in _HTTP_METHODS:
            method = "OTHER"
        labels = (method, f"{status_code // 100}xx", route_template)
        HTTP_REQUESTS.labels(*labels).inc()
        HTTP_REQUEST_DURATION.labels(*labels).observe(perf_counter() - started_at)


def metrics_response() -> Response:
    return Response(
        content=generate_latest(REGISTRY),
        media_type=CONTENT_TYPE_LATEST,
    )
