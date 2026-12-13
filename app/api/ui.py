from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

router = APIRouter()
STATIC_DIR = Path(__file__).resolve().parents[1] / "static"

_CSP = (
    "default-src 'none'; "
    "script-src 'self' https://cdn.jsdelivr.net; "
    "style-src 'self'; "
    "img-src 'self' blob: data:; "
    "connect-src 'self'; "
    "font-src 'self'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'; "
    "object-src 'none'"
)


def _page(filename: str) -> FileResponse:
    return FileResponse(
        STATIC_DIR / filename,
        media_type="text/html",
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": _CSP,
            "Referrer-Policy": "same-origin",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/", response_class=FileResponse, include_in_schema=False)
def landing_page() -> FileResponse:
    return _page("ui_landing.html")


@router.get("/login", response_class=FileResponse, include_in_schema=False)
def login_page() -> FileResponse:
    return _page("ui_login.html")


@router.get("/signup", response_class=FileResponse, include_in_schema=False)
def signup_page() -> FileResponse:
    return _page("ui_signup.html")


@router.get("/dashboard", response_class=FileResponse, include_in_schema=False)
def dashboard_page() -> FileResponse:
    return _page("ui_dashboard.html")


@router.get("/dashboard/links", response_class=FileResponse, include_in_schema=False)
def links_page() -> FileResponse:
    return _page("ui_links.html")


@router.get("/dashboard/analytics", response_class=FileResponse, include_in_schema=False)
def dashboard_analytics_page() -> FileResponse:
    return _page("ui_analytics.html")


@router.get(
    "/dashboard/links/{short_code}",
    response_class=FileResponse,
    include_in_schema=False,
)
def link_detail_page(short_code: str) -> FileResponse:
    return _page("ui_link_detail.html")


@router.get("/logout", response_class=FileResponse, include_in_schema=False)
def logout_page() -> FileResponse:
    return _page("ui_logout.html")
