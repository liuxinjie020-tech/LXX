from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin,urlparse

import httpx

from .security import validate_public_http_url


async def fetch_public_text(url: str, max_bytes: int = 1_000_000, max_redirects: int = 3) -> tuple[str,str]:
    """Fetch public HTML/text only; resolve and validate every redirect hop."""
    current=url
    timeout=httpx.Timeout(10.0,connect=5.0)
    async with httpx.AsyncClient(timeout=timeout,follow_redirects=False) as client:
        for hop in range(max_redirects+1):
            validate_public_http_url(current)
            host=urlparse(current).hostname
            try: pinned=socket.getaddrinfo(host,None,type=socket.SOCK_STREAM)
            except OSError as exc: raise ValueError("URL host could not be resolved") from exc
            addresses={ipaddress.ip_address(item[4][0].split("%",1)[0]) for item in pinned}
            if not addresses or any(not address.is_global for address in addresses):
                raise ValueError("Non-public network destinations are not accepted")
            request=client.build_request("GET",current,headers={"User-Agent":"DailyPM/0.1"})
            response=await client.send(request,stream=True)
            if response.status_code in {301,302,303,307,308}:
                location=response.headers.get("location")
                await response.aclose()
                if not location or hop>=max_redirects: raise ValueError("Too many or invalid redirects")
                current=urljoin(current,location)
                continue
            try:
                response.raise_for_status()
                content_type=response.headers.get("content-type","").lower()
                if "text/html" not in content_type and "text/plain" not in content_type:
                    raise ValueError("URL does not contain readable HTML or text")
                chunks=[]; total=0
                async for chunk in response.aiter_bytes():
                    total+=len(chunk)
                    if total>max_bytes: raise ValueError("URL content exceeds size limit")
                    chunks.append(chunk)
                body=b"".join(chunks)
                encoding=response.encoding or "utf-8"
                return body.decode(encoding,errors="replace")[:max_bytes],str(response.url)
            finally:
                await response.aclose()
    raise ValueError("Could not retrieve URL")
