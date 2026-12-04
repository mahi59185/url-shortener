import ipaddress
import os

from starlette.requests import Request


def get_client_ip(request: Request) -> str:
    peer_ip = request.client.host if request.client is not None else "unknown"
    trusted_proxy_ip = os.environ.get("TRUSTED_PROXY_IP")
    if trusted_proxy_ip is None or peer_ip != trusted_proxy_ip:
        return peer_ip

    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for is None:
        return peer_ip
    try:
        return str(ipaddress.ip_address(forwarded_for.strip()))
    except ValueError:
        return peer_ip
