from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse


def validate_public_http_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only http(s) URLs are accepted")
    if parsed.username or parsed.password:
        raise ValueError("URLs with embedded credentials are not accepted")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "metadata.google.internal"} or host.endswith(".localhost") or host.endswith(".local"):
        raise ValueError("Local network destinations are not accepted")
    try:
        addresses = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addresses = {ipaddress.ip_address(item[4][0].split("%",1)[0]) for item in socket.getaddrinfo(host, None)}
        except OSError as exc:
            raise ValueError("URL host could not be resolved") from exc
    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("Non-public network destinations are not accepted")
    return url


def is_authorized(open_id: str | None, allowed_ids: frozenset[str]) -> bool:
    return bool(open_id and allowed_ids and open_id in allowed_ids)
