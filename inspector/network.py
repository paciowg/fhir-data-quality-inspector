"""Bounded HTTP access to configured public services; redirects are forbidden."""
from __future__ import annotations

import ipaddress
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .common import InspectionError


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def allowed_url(base: str, target: str) -> str:
    """Constrain attachment and pagination URLs to the configured FHIR path."""
    url = urljoin(base.rstrip("/") + "/", target)
    expected, actual = urlsplit(base), urlsplit(url)
    path = unquote(actual.path)
    if (actual.scheme != "https" or actual.netloc != expected.netloc
            or actual.username or actual.password or actual.fragment
            or "\\" in path or "%" in path or any(part in ("..", ".") for part in path.split("/"))
            or not (path == expected.path or path.startswith(expected.path.rstrip("/") + "/"))):
        raise InspectionError("blocked-url", "URL is outside the configured source boundary")
    return url


class Client:
    def __init__(self, base: str, timeout: int = 30, max_bytes: int = 20 * 1024 * 1024):
        self.base, self.timeout, self.max_bytes = base, timeout, max_bytes
        self.opener = build_opener(NoRedirect())
        self.events = []

    def request(self, target: str, method: str = "GET", data: bytes | None = None,
                headers: dict | None = None) -> tuple[bytes, dict]:
        for attempt in range(3):
            try:
                result = self._request(target, method, data, headers)
                self.events.append({"target": target, "method": method, "attempt": attempt + 1, "result": "received"})
                return result
            except InspectionError as error:
                self.events.append({"target": target, "method": method, "attempt": attempt + 1,
                                    "error": error.code, "status": error.http_status})
                if method != "GET" or error.http_status not in (429, 500, 502, 503, 504) or attempt == 2:
                    raise
                time.sleep(attempt + 1)

    def _request(self, target: str, method: str, data: bytes | None, headers: dict | None) -> tuple[bytes, dict]:
        url = allowed_url(self.base, target)
        try:
            addresses = socket.getaddrinfo(urlsplit(url).hostname, 443, type=socket.SOCK_STREAM)
            if any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
                raise InspectionError("blocked-address", "Configured public service resolved to a nonpublic address")
            request = Request(url, data=data, method=method,
                              headers={"Accept": "application/fhir+json", "Accept-Encoding": "identity",
                                       "Content-Type": "application/fhir+json", **(headers or {})})
            with self.opener.open(request, timeout=self.timeout) as response:
                raw = response.read(self.max_bytes + 1)
                if len(raw) > self.max_bytes:
                    raise InspectionError("payload-limit", "Response exceeds the configured byte limit")
                return raw, dict(response.headers)
        except HTTPError as error:
            raise InspectionError("http-error", f"Remote service returned HTTP {error.code}", error.code) from error
        except (URLError, TimeoutError, socket.gaierror, OSError) as error:
            raise InspectionError("network-unavailable", f"Remote request failed: {type(error).__name__}") from error
