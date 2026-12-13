import asyncio

import pytest
from prometheus_client.parser import text_string_to_metric_families

from app.models import Link
from app.observability import HttpMetricsMiddleware, metrics_response
from app.services.redis_cache import RedisLinkCache


def _sample_value(text: str, family_name: str, sample_name: str, labels: dict[str, str]) -> float:
    for family in text_string_to_metric_families(text):
        if family.name == family_name:
            for sample in family.samples:
                if sample.name == sample_name and sample.labels == labels:
                    return sample.value
    return 0


def test_metrics_returns_prometheus_text_format(client) -> None:
    response = client.get("/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain; version=0.0.4")
    assert b"# HELP http_requests_total" in response.content
    assert b"# TYPE http_request_duration_seconds histogram" in response.content


def test_request_counter_and_histogram_use_route_template(client, session) -> None:
    link = Link(short_code="Metric1", original_url="https://target.example/")
    session.add(link)
    session.commit()

    before = client.get("/metrics").text
    response = client.get(f"/{link.short_code}")
    after = client.get("/metrics").text

    assert response.status_code == 302
    labels = {
        "method": "GET",
        "status_class": "3xx",
        "route": "/{short_code}",
    }
    assert _sample_value(after, "http_requests", "http_requests_total", labels) == (
        _sample_value(before, "http_requests", "http_requests_total", labels) + 1
    )
    assert _sample_value(
        after,
        "http_request_duration_seconds",
        "http_request_duration_seconds_count",
        labels,
    ) == _sample_value(
        before,
        "http_request_duration_seconds",
        "http_request_duration_seconds_count",
        labels,
    ) + 1
    assert f'route="{link.short_code}"' not in after


def test_cache_hit_and_miss_are_prometheus_counters(client) -> None:
    class FakeRedis:
        def __init__(self) -> None:
            self.values: dict[str, str] = {}

        def get(self, name: str) -> str | None:
            return self.values.get(name)

        def setex(self, name: str, time: int, value: str) -> None:
            self.values[name] = value

        def delete(self, *names: str) -> int:
            return sum(self.values.pop(name, None) is not None for name in names)

    cache = RedisLinkCache(client=FakeRedis())
    before = client.get("/metrics").text

    assert cache.get("metrics-miss") is None
    cache.set("metrics-hit", "cached", 30)
    assert cache.get("metrics-hit") == "cached"

    after = client.get("/metrics").text
    assert _sample_value(
        after,
        "redirect_cache_requests",
        "redirect_cache_requests_total",
        {"result": "miss"},
    ) == _sample_value(
        before,
        "redirect_cache_requests",
        "redirect_cache_requests_total",
        {"result": "miss"},
    ) + 1
    assert _sample_value(
        after,
        "redirect_cache_requests",
        "redirect_cache_requests_total",
        {"result": "hit"},
    ) == _sample_value(
        before,
        "redirect_cache_requests",
        "redirect_cache_requests_total",
        {"result": "hit"},
    ) + 1


def test_metrics_endpoint_is_not_counted_in_its_own_request_metrics(client) -> None:
    before = client.get("/metrics").text
    before_total = sum(
        sample.value
        for family in text_string_to_metric_families(before)
        if family.name == "http_requests"
        for sample in family.samples
        if sample.name == "http_requests_total"
    )

    response = client.get("/metrics")
    after = response.text
    after_total = sum(
        sample.value
        for family in text_string_to_metric_families(after)
        if family.name == "http_requests"
        for sample in family.samples
        if sample.name == "http_requests_total"
    )

    assert after_total == before_total
    assert 'route="/metrics"' not in after


def test_ui_detail_route_uses_a_template_label(client) -> None:
    before = client.get("/metrics").text

    assert client.get("/dashboard/links/Abc1234").status_code == 200
    assert client.get("/dashboard/links/Xyz5678").status_code == 200

    after = client.get("/metrics").text
    labels = {
        "method": "GET",
        "status_class": "2xx",
        "route": "/dashboard/links/{short_code}",
    }
    assert _sample_value(after, "http_requests", "http_requests_total", labels) == (
        _sample_value(before, "http_requests", "http_requests_total", labels) + 2
    )
    assert "route=\"Abc1234\"" not in after
    assert "route=\"Xyz5678\"" not in after


def test_ui_page_routes_use_fixed_metrics_labels(client) -> None:
    paths = {
        "/": "/",
        "/dashboard/links": "/dashboard/links",
        "/dashboard/analytics": "/dashboard/analytics",
    }
    before = client.get("/metrics").text

    for path in paths:
        assert client.get(path).status_code == 200

    after = client.get("/metrics").text
    for path, route in paths.items():
        labels = {"method": "GET", "status_class": "2xx", "route": route}
        assert _sample_value(after, "http_requests", "http_requests_total", labels) == (
            _sample_value(before, "http_requests", "http_requests_total", labels) + 1
        )
    assert "route=\"Abc1234\"" not in after


def test_static_assets_do_not_increment_http_metrics(client) -> None:
    before = client.get("/metrics").text
    before_total = sum(
        sample.value
        for family in text_string_to_metric_families(before)
        if family.name == "http_requests"
        for sample in family.samples
        if sample.name == "http_requests_total"
    )

    assert client.get("/assets/ui.js").status_code == 200
    after = client.get("/metrics").text
    after_total = sum(
        sample.value
        for family in text_string_to_metric_families(after)
        if family.name == "http_requests"
        for sample in family.samples
        if sample.name == "http_requests_total"
    )

    assert after_total == before_total


def test_nonstandard_method_uses_bounded_label() -> None:
    async def responder(scope, receive, send) -> None:
        await send({"type": "http.response.start", "status": 404, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message) -> None:
        return None

    before = metrics_response().body.decode()
    scope = {"type": "http", "path": "/dynamic-path", "method": "PURGE"}

    asyncio.run(HttpMetricsMiddleware(responder)(scope, receive, send))

    after = metrics_response().body.decode()
    labels = {"method": "OTHER", "status_class": "4xx", "route": "unmatched"}
    assert _sample_value(after, "http_requests", "http_requests_total", labels) == (
        _sample_value(before, "http_requests", "http_requests_total", labels) + 1
    )


def test_unhandled_application_error_is_counted_as_server_error() -> None:
    async def failing_app(scope, receive, send) -> None:
        raise RuntimeError("synthetic failure")

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message) -> None:
        return None

    before = metrics_response().body.decode()
    scope = {"type": "http", "path": "/broken", "method": "GET"}

    with pytest.raises(RuntimeError, match="synthetic failure"):
        asyncio.run(HttpMetricsMiddleware(failing_app)(scope, receive, send))

    after = metrics_response().body.decode()
    labels = {"method": "GET", "status_class": "5xx", "route": "unmatched"}
    assert _sample_value(after, "http_requests", "http_requests_total", labels) == (
        _sample_value(before, "http_requests", "http_requests_total", labels) + 1
    )
